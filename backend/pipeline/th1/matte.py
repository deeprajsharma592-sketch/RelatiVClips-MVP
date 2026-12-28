"""Local prepass for a locked, single presenter. Requires MODNet and a measured crop."""
import subprocess
import numpy as np
import cv2

TRANSITION_SECONDS = 0.45
BOARD_BG = {"dark": (9, 8, 8), "light": (232, 235, 236)}


def _smootherstep(value):
    x = max(0.0, min(1.0, float(value)))
    return x * x * x * (x * (x * 6 - 15) + 10)


def _rounded_box_mask(xx, yy, dx, dy, dw, dh, radius):
    """Anti-aliased rounded-rectangle mask on the 1080x1920 destination canvas."""
    cx, cy = dx + dw / 2, dy + dh / 2
    qx = np.abs(xx - cx) - (dw / 2 - radius)
    qy = np.abs(yy - cy) - (dh / 2 - radius)
    ax = np.maximum(qx, 0.0)
    ay = np.maximum(qy, 0.0)
    dist = np.sqrt(ax * ax + ay * ay) + np.minimum(np.maximum(qx, qy), 0.0) - radius
    return np.clip(0.5 - dist, 0.0, 1.0).astype(np.float32)


def _morph_canvas(frame, alpha_crop, box, *, width, height, source_width, source_height):
    """Move the speaker between the board window and full-frame portrait."""
    p = float(box["p"])
    bg = BOARD_BG[box["layout"]]
    xx, yy = box["xx"], box["yy"]
    dx = 40.0 * (1.0 - p)
    dy = 1440.0 * (1.0 - p)
    dw = 1000.0 + 80.0 * p
    win_h = box["window_h"]
    dh = win_h + (1920.0 - win_h) * p
    radius = 32.0 * (1.0 - p)
    aspect = dw / dh
    view_h = box["source_view_h"] + (source_height - box["source_view_h"]) * p
    view_w = view_h * aspect
    if view_w > source_width:
        view_w = float(source_width)
        view_h = view_w / aspect
    cx = box["cx_board"] + (box["cx_face"] - box["cx_board"]) * p
    sx = min(max(cx - view_w / 2, 0.0), max(0.0, source_width - view_w))
    sy = source_height - view_h
    scale = dw / view_w
    tx = dx - sx * scale
    ty = dy - sy * scale
    matrix = np.float32([[scale, 0.0, tx], [0.0, scale, ty]])
    warped = cv2.warpAffine(frame, matrix, (width, height), flags=cv2.INTER_LINEAR,
                            borderMode=cv2.BORDER_REPLICATE)
    alpha_full = np.zeros((source_height, source_width), np.float32)
    a = box["x_board"]
    b = a + box["cw_board"]
    alpha_full[:, a:b] = alpha_crop
    warped_alpha = cv2.warpAffine(alpha_full, matrix, (width, height), flags=cv2.INTER_LINEAR,
                                  borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    box_mask = _rounded_box_mask(xx, yy, dx, dy, dw, dh, radius)
    mask = np.maximum(box_mask, np.clip(warped_alpha, 0.0, 1.0))[..., None]
    out = warped.astype(np.float32) * mask + np.array(bg, np.float32) * (1.0 - mask)
    return np.clip(out, 0, 255).astype(np.uint8)


def compose(source, output, timeline, *, center_x, crown_y, fps=30):
    """Precompose the presenter into a 1080x1920 source, retaining the voice track."""
    from ..text_behind import _modnet_segmenter
    model = _modnet_segmenter()
    if not model:
        raise RuntimeError("No MODNet model installed")
    if not (0 < center_x < 1 and 0 <= crown_y < .65):
        raise ValueError("Use normalized subject coordinates")
    if any(r["layout"] not in ("light", "dark", "face") for r in timeline["runs"]):
        raise ValueError("Prepass supports board and portrait runs only")
    predict, _ = model
    cap = cv2.VideoCapture(str(source))
    w, h = int(cap.get(3)), int(cap.get(4))
    cap.release()
    if not w or not h:
        raise ValueError("Unreadable video")

    # Portrait and board crop geometry, shared by the static and moving frames.
    cw_face = min(w, round(h * 9 / 16))
    x_face = int(np.clip(center_x * w - cw_face / 2, 0, w - cw_face))
    cw_board = min(w, round(h * 1.47))
    x_board = int(np.clip(center_x * w - cw_board / 2, 0, w - cw_board))
    tile_height = round(h * 1000 / cw_board)
    y_tile = min(1345 - round(crown_y * tile_height), 1920 - tile_height)
    if y_tile < 0 or y_tile > 1440:
        raise ValueError("Subject needs manual framing")
    window_start = 1440 - y_tile
    window_rows = tile_height - window_start
    source_view_h = h * window_rows / tile_height
    window_h = 1000.0 * source_view_h / cw_board
    runs = [(int(r["t0"] * fps + .5), int(r["t1"] * fps + .5), r["layout"]) for r in timeline["runs"]]
    transition_frames = max(1, int(round(TRANSITION_SECONDS * fps)))
    gate_1000 = np.clip((330 - np.abs(np.arange(1000) - 500)) / 60, 0, 1).astype(np.float32)
    gate = cv2.resize(gate_1000[None, :], (cw_board, 1), interpolation=cv2.INTER_LINEAR).ravel()
    xx = (np.arange(1080, dtype=np.float32) + .5)[None, :]
    yy = (np.arange(1920, dtype=np.float32) + .5)[:, None]

    base = ["ffmpeg", "-nostdin", "-v", "error"]
    reader = subprocess.Popen(base + ["-i", str(source), "-an", "-vf", f"fps={fps}",
        "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE)
    count = masked = 0
    previous = None
    try:
        with subprocess.Popen(base + ["-f", "rawvideo", "-s", "1080x1920", "-r", str(fps),
                "-pix_fmt", "bgr24", "-i", "-", "-i", str(source), "-map", "0:v", "-map", "1:a:0",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "15", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-n", str(output)], stdin=subprocess.PIPE) as enc:
            while data := reader.stdout.read(w*h*3):
                frame = np.frombuffer(data, np.uint8).reshape(h, w, 3)
                run_index = -1
                layout = "face"
                for idx, (start_f, end_f, name) in enumerate(runs):
                    if start_f <= count < end_f:
                        run_index, layout = idx, name
                        break
                morph = None
                if run_index >= 0 and run_index + 1 < len(runs):
                    cur_start, cur_end, current = runs[run_index]
                    next_start, _, nxt = runs[run_index + 1]
                    crossing = ((current in ("dark", "light") and nxt == "face") or
                                (current == "face" and nxt in ("dark", "light")))
                    if crossing and next_start == cur_end:
                        t_start = max(cur_start, next_start - transition_frames)
                        length = next_start - t_start
                        if t_start <= count < next_start:
                            u = (count - t_start + 1) / max(1, length)
                            if u >= 1.0 - 1e-9:
                                layout = nxt
                            else:
                                eased = _smootherstep(u)
                                face_p = eased if current in ("dark", "light") else 1.0 - eased
                                morph = {
                                    "p": face_p,
                                    "layout": current if current in ("dark", "light") else nxt,
                                    "xx": xx, "yy": yy,
                                    "x_board": x_board, "cw_board": cw_board,
                                    "cx_board": x_board + cw_board / 2,
                                    "cx_face": x_face + cw_face / 2,
                                    "source_view_h": source_view_h,
                                    "window_h": window_h,
                                }
                if morph is not None:
                    # Predict on the wider crop so the crown keeps its soft matte while moving.
                    crop = frame[:, x_board:x_board+cw_board]
                    alpha = predict(crop[:, :, ::-1].copy())
                    if not .03 < float(alpha.mean()) < .9:
                        raise ValueError(f"Invalid matte at frame {count}")
                    if previous is not None:
                        alpha = .82 * alpha + .18 * previous
                    previous = alpha
                    gated = alpha * gate[None, :]
                    out = _morph_canvas(frame, gated, morph, width=1080, height=1920,
                                        source_width=w, source_height=h)
                    masked += 1
                elif layout == "face":
                    previous = None
                    out = cv2.resize(frame[:, x_face:x_face+cw_face], (1080, 1920))
                else:
                    # Restrict inference to the host. Keep source pixels below the seam.
                    crop = frame[:, x_board:x_board+cw_board]
                    alpha = predict(crop[:, :, ::-1].copy())
                    if not .03 < float(alpha.mean()) < .9:
                        raise ValueError(f"Invalid matte at frame {count}")
                    if previous is not None:
                        alpha = .82 * alpha + .18 * previous
                    previous = alpha
                    out = np.full((1920, 1080, 3), BOARD_BG.get(layout, BOARD_BG["dark"]), np.uint8)
                    tile = cv2.resize(crop, (1000, tile_height))
                    mask = cv2.resize(alpha, (1000, tile_height))
                    # A fixed centered presenter cannot occupy the far corners
                    # above the seam. Feather out unrelated bright background islands.
                    mask *= gate_1000[None, :]
                    # Rounded top corners of background window, union with subject.
                    gy, gx = np.ogrid[:tile_height, :1000]
                    dx = np.maximum(0, 32 - np.minimum(gx, 999 - gx))
                    dy = np.maximum(0, window_start + 32 - gy)
                    mask[dx*dx + dy*dy <= 32*32] = 1
                    size = min(1920 - y_tile, tile_height)
                    m = mask[:size, :, None]
                    view = out[y_tile:y_tile+size, 40:1040]
                    view[:] = m * tile[:size] + (1 - m) * view
                    masked += 1
                enc.stdin.write(out.tobytes())
                count += 1
            enc.stdin.close()
        if enc.returncode or reader.wait() or not masked:
            raise RuntimeError("TH1 precomposition failed")
    finally:
        reader.stdout.close()
        if reader.poll() is None:
            reader.terminate()
        reader.wait()
    return {"frames": count, "masked": masked}
