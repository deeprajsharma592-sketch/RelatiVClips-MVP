"""Contract tests for static-crop spans and the FFmpeg static crop fast path.

Contract under test (implemented in parallel):

* ``framing.static_spans.plan_spans(frames, src_w, src_h)`` returns truthy
  spans or ``None``.  Only safe, exact, even-integer, static SINGLE spans
  (frames with faces or ``is_content_crop``) qualify, either alone or mixed
  with full-frame FIT_BLUR frames.
* ``FRAMING_STATIC_CROP_FAST_PATH=1`` makes ``framing.s9_render.render_video``
  return ``fast_path == "ffmpeg_static_crop"``.  Movement within a shot,
  unsafe frames, missing faces, zoom, spans shorter than 8 frames, stacks,
  content boxes, progress callbacks and debug overlays must stay on the
  Python renderer.
"""

from __future__ import annotations

import copy
import json
import shutil
import subprocess
from pathlib import Path

import cv2
import numpy as np
import pytest

from framing.config import get_binary_paths, load_config

# Tiny source: 256x160 landscape, 28 frames at 30000/1001 fps, with audio.
SRC_W, SRC_H = 256, 160
FPS_NUM, FPS_DEN = 30000, 1001
N_FRAMES = 28
TARGET_W, TARGET_H = 108, 192
# Even-integer portrait crop [x1, y1, x2, y2] -> 72x128 (9:16), inside bounds.
CROP = [92, 16, 164, 144]
FACE = [104.0, 24.0, 48.0, 56.0]

# Source layout (BGR):
#   outside the crop           -> red   (0, 0, 255)
#   crop rows  0..15 (abs 16..31) -> green (0, 255, 0)
#   crop rows 16..127 (abs 32..143) -> blue  (255, 0, 0)
# After a 72x128 -> 108x192 scale the green/blue split sits at row 24.
GREEN_BAND = (16, 32)
BLUE_BAND = (32, 144)
EXPECTED_SPLIT_ROW = 24

# Plan layout: SINGLE[0:8] + FIT_BLUR[8:16] + SINGLE[16:28].
# Every span (including the full FIT_BLUR span) is at least 8 frames long.
FIT_RANGE = (8, 16)
EXPECTED_STATES = ["SINGLE"] * 8 + ["FIT_BLUR"] * 8 + ["SINGLE"] * 12

ASS_CAPTIONS = """[Script Info]
ScriptType: v4.00+
PlayResX: 108
PlayResY: 192
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Montserrat ExtraBold,24,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,1,0,2,4,4,10,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.00,0:00:01.00,Default,,0,0,0,,TEST
"""


# ---------------------------------------------------------------------------
# Plan-frame builders (mirror framing/run.py plan_frames shapes)
# ---------------------------------------------------------------------------


def _t(idx: int) -> float:
    return round(idx * FPS_DEN / FPS_NUM, 6)


def _single(
    idx: int,
    *,
    crop=CROP,
    faces=(FACE,),
    content: bool = False,
    unsafe: bool = False,
    zoom: float = 1.0,
    shot=0,
):
    face_list = [list(b) for b in faces]
    return {
        "frame_idx": idx,
        "t": _t(idx),
        "shot_id": shot,
        "state": "SINGLE",
        "layout_type": "single_face",
        "crop": list(crop),
        "speaker": "P1",
        "is_unsafe": bool(unsafe),
        "contains_face": True,
        "contains_face_margin": True,
        "face_valid": True,
        "face_present": bool(face_list),
        "is_content_crop": bool(content),
        "faces": face_list,
        "track_id": 1,
        "zoom_scale": zoom,
    }


def _fit(idx: int, *, content_box=None, shot=1, faces=()):
    face_list = [list(b) for b in faces]
    return {
        "frame_idx": idx,
        "t": _t(idx),
        "shot_id": shot,
        "state": "FIT_BLUR",
        "layout_type": "blur_fit",
        "fit_reason": "no_face",
        "content_box": list(content_box) if content_box is not None else None,
        "speaker": "unknown",
        "faces": face_list,
        "is_unsafe": False,
        "contains_face": True,
        "contains_face_margin": True,
        "face_valid": True,
        "face_present": bool(face_list),
        "zoom_scale": 1.0,
    }


def _stack(idx: int, *, state: str = "STACK", shot=0):
    frame = {
        "frame_idx": idx,
        "t": _t(idx),
        "shot_id": shot,
        "state": state,
        "layout_type": "stack_2",
        "panels": [
            {
                "panel": "top",
                "label": "P1",
                "track": "T1",
                "track_id": 1,
                "crop": {"x1": 0.0, "y1": 0.0, "w": 128.0, "h": 160.0},
                "face_box": [10.0, 20.0, 40.0, 50.0],
                "is_unsafe": False,
            },
            {
                "panel": "bottom",
                "label": "P2",
                "track": "T2",
                "track_id": 2,
                "crop": {"x1": 128.0, "y1": 0.0, "w": 128.0, "h": 160.0},
                "face_box": [140.0, 20.0, 40.0, 50.0],
                "is_unsafe": False,
            },
        ],
        "speaker": "P1",
        "is_unsafe": False,
        "contains_face": True,
        "contains_face_margin": True,
        "face_valid": True,
        "face_present": True,
        "faces": [[10.0, 20.0, 40.0, 50.0], [140.0, 20.0, 40.0, 50.0]],
        "zoom_scale": 1.0,
    }
    if state == "CONTEXT_STACK":
        frame["layout_type"] = "facecam_stack"
        frame["crop"] = list(CROP)
        frame["context_position"] = "top"
        frame["scene_crop"] = [0.0, 0.0, float(SRC_W), float(SRC_H)]
    return frame


def _single_plan(n: int = 12, *, shot=0, **kwargs):
    return [_single(i, shot=shot, **kwargs) for i in range(n)]


def _mixed_plan():
    return (
        [_single(i, shot=0) for i in range(8)]
        + [_fit(i, shot=1) for i in range(FIT_RANGE[0], FIT_RANGE[1])]
        + [_single(i, shot=2) for i in range(FIT_RANGE[1], N_FRAMES)]
    )


def _plan_spans(frames, src_w: int = SRC_W, src_h: int = SRC_H):
    from framing.static_spans import plan_spans

    return plan_spans(frames, src_w, src_h)


# ---------------------------------------------------------------------------
# Unit tests: plan_spans contract
# ---------------------------------------------------------------------------


def test_static_single_span_with_faces_returns_spans():
    assert _plan_spans(_single_plan(12))


def test_static_single_span_with_content_crop_and_no_faces_returns_spans():
    assert _plan_spans(_single_plan(12, faces=(), content=True))


def test_integral_float_crop_values_are_accepted():
    # framing/run.py stores crops as floats rounded to 3 decimals.
    crop = [float(v) for v in CROP]
    assert all(isinstance(v, float) for v in crop)
    assert _plan_spans(_single_plan(12, crop=crop))


def test_static_single_span_mixed_with_full_fit_blur_returns_spans():
    assert _plan_spans(_mixed_plan())


def test_eight_frame_static_span_is_long_enough():
    assert _plan_spans(_single_plan(8))


@pytest.mark.parametrize("n", [1, 4, 5, 7])
def test_short_static_spans_are_rejected(n):
    assert _plan_spans(_single_plan(n)) is None


def test_movement_within_shot_is_rejected():
    # Camera pans every frame (still even integers, still in bounds).
    frames = [
        _single(i, crop=[92 + 2 * i, 16, 164 + 2 * i, 144], shot=0)
        for i in range(20)
    ]
    assert _plan_spans(frames) is None


def test_periodic_movement_within_shot_is_rejected():
    # Four-frame holds while the crop drifts 20 px inside one shot: beyond the
    # 16 px jitter tolerance, so the plan must fall back to OpenCV.
    frames = [
        _single(i, crop=[92 + 4 * (i // 4), 16, 164 + 4 * (i // 4), 144], shot=0)
        for i in range(24)
    ]
    assert _plan_spans(frames) is None


def test_small_zoom_is_applied_as_centred_crop():
    spans = _plan_spans(_single_plan(12, zoom=1.04))
    assert spans, "small zooms are normal in real plans"
    span = spans[0]
    assert span["w"] < 72 and span["h"] < 128  # 1.04× narrower than the crop
    assert span["w"] % 2 == 0 and span["h"] % 2 == 0


def test_unsafe_single_frames_are_rejected():
    assert _plan_spans(_single_plan(12, unsafe=True)) is None


def test_missing_face_without_content_crop_is_rejected():
    assert _plan_spans(_single_plan(12, faces=(), content=False)) is None


@pytest.mark.parametrize("zoom", [1.2, 1.5])
def test_large_zooms_are_rejected(zoom):
    assert _plan_spans(_single_plan(12, zoom=zoom)) is None


@pytest.mark.parametrize(
    "crop",
    [
        [93, 16, 165, 144],  # odd x1 (even width)
        [92, 16, 165, 144],  # odd x2 -> odd width
        [92, 17, 164, 145],  # odd y1 -> odd height
        [92.0, 16.0, 164.5, 144.0],  # fractional x2
        [92.5, 16.0, 164.5, 144.0],  # fractional x1/x2
    ],
)
def test_non_even_crops_are_snapped(crop):
    spans = _plan_spans(_single_plan(12, crop=crop))
    assert spans, "tracking jitter must snap, not reject the plan"
    span = spans[0]
    assert all(value % 2 == 0 for value in (span["x1"], span["y1"], span["w"], span["h"]))
    # Snapping may shift outward by at most 2 px per edge.
    x1, y1, x2, y2 = crop
    assert abs(span["x1"] - x1) <= 2 and abs(span["y1"] - y1) <= 2
    assert abs((span["x1"] + span["w"]) - x2) <= 2
    assert abs((span["y1"] + span["h"]) - y2) <= 2


@pytest.mark.parametrize(
    "crop",
    [
        [200, 16, 280, 144],  # x2 beyond src_w
        [-4, 16, 68, 144],  # negative x1
        [92, -8, 164, 120],  # negative y1
        [92, 16, 164, 168],  # y2 beyond src_h
    ],
)
def test_out_of_bounds_crops_are_clamped(crop):
    spans = _plan_spans(_single_plan(12, crop=crop))
    assert spans, "out-of-bounds crops clamp into the frame"
    span = spans[0]
    assert span["x1"] >= 0 and span["y1"] >= 0
    assert span["x1"] + span["w"] <= 320 and span["y1"] + span["h"] <= 240


@pytest.mark.parametrize("crop", [[92, 16, 92, 144], [92, 16, 164, 16]])
def test_zero_area_crops_are_rejected(crop):
    assert _plan_spans(_single_plan(12, crop=crop)) is None


@pytest.mark.parametrize("state", ["STACK", "CONTEXT_STACK"])
def test_stack_frames_are_rejected(state):
    assert _plan_spans([_stack(i, state=state) for i in range(12)]) is None


def test_static_single_span_mixed_with_stack_is_rejected():
    frames = [_single(i, shot=0) for i in range(14)] + [
        _stack(i, state="STACK", shot=1) for i in range(14, N_FRAMES)
    ]
    assert _plan_spans(frames) is None


def test_short_fit_blur_span_between_static_spans_is_rejected():
    # 12-frame static SINGLE spans on both sides, but only a 4-frame FIT_BLUR
    # hold in the middle: every span must last at least 8 frames.
    frames = (
        [_single(i, shot=0) for i in range(12)]
        + [_fit(i, shot=1) for i in range(12, 16)]
        + [_single(i, shot=2) for i in range(16, 28)]
    )
    assert _plan_spans(frames) is None


def test_fit_blur_with_content_box_is_rejected():
    frames = [_single(i, shot=0) for i in range(14)] + [
        _fit(i, content_box=[40, 10, 176, 140], shot=1) for i in range(14, N_FRAMES)
    ]
    assert _plan_spans(frames) is None


def test_pure_full_fit_blur_has_no_static_single_spans():
    assert _plan_spans([_fit(i) for i in range(N_FRAMES)]) is None


def test_empty_frames_returns_none():
    assert _plan_spans([]) is None


# ---------------------------------------------------------------------------
# FFmpeg fixtures for the render gate / integration tests
# ---------------------------------------------------------------------------


def _binary_available(binary: str) -> bool:
    return bool(shutil.which(binary)) or Path(binary).is_file()


@pytest.fixture(autouse=True)
def _deterministic_env(monkeypatch):
    for key in (
        "FRAMING_STATIC_CROP_FAST_PATH",
        "FRAMING_FFMPEG_PRESET",
        "FFMPEG_PRESET",
        "RELATIV_OPENING_IMPACT",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("FFMPEG_ENCODER", "libx264")


@pytest.fixture(scope="module")
def binaries():
    paths = get_binary_paths()
    if not _binary_available(paths["ffmpeg"]):
        pytest.skip("ffmpeg not available")
    if not _binary_available(paths["ffprobe"]):
        pytest.skip("ffprobe not available")
    return paths


def _source_frames(n_frames: int):
    frames = []
    for _ in range(n_frames):
        frame = np.zeros((SRC_H, SRC_W, 3), dtype=np.uint8)
        frame[:, :] = (0, 0, 255)  # red outside the crop (BGR)
        frame[GREEN_BAND[0] : GREEN_BAND[1], CROP[0] : CROP[2]] = (0, 255, 0)
        frame[BLUE_BAND[0] : BLUE_BAND[1], CROP[0] : CROP[2]] = (255, 0, 0)
        frames.append(frame)
    return frames


def _encode_source(binaries, path: Path, n_frames: int) -> bool:
    frames = _source_frames(n_frames)
    cmd = [
        binaries["ffmpeg"], "-y", "-hide_banner", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{SRC_W}x{SRC_H}",
        "-r", f"{FPS_NUM}/{FPS_DEN}", "-i", "-",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=1.2",
        "-map", "0:v", "-map", "1:a",
        "-frames:v", str(n_frames),
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "96k", "-shortest",
        str(path),
    ]
    res = subprocess.run(
        cmd, input=b"".join(f.tobytes() for f in frames), capture_output=True
    )
    return res.returncode == 0


@pytest.fixture(scope="module")
def tiny_clip(binaries, tmp_path_factory):
    path = tmp_path_factory.mktemp("static_spans_src") / "src.mp4"
    if not _encode_source(binaries, path, N_FRAMES):
        pytest.skip("ffmpeg could not build tiny fixture")
    return path


@pytest.fixture(scope="module")
def render_cfg():
    cfg = load_config()
    cfg["output"].update(
        {"width": TARGET_W, "height": TARGET_H, "crf": 18, "preset": "ultrafast"}
    )
    cfg["render"]["opening_impact"] = False
    cfg["fallback"].update({"style": "blur_fit", "ffmpeg_fast_path": True})
    return cfg


def _render(
    out_dir: Path,
    clip: Path,
    cfg: dict,
    *,
    flag,
    name: str,
    plan=None,
    debug_overlay: bool = False,
    progress_cb=None,
    subtitle_path=None,
):
    from framing.s9_render import render_video

    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / name
    with pytest.MonkeyPatch.context() as mp:
        for key in (
            "FRAMING_STATIC_CROP_FAST_PATH",
            "FRAMING_FFMPEG_PRESET",
            "FFMPEG_PRESET",
            "RELATIV_OPENING_IMPACT",
        ):
            mp.delenv(key, raising=False)
        mp.setenv("FFMPEG_ENCODER", "libx264")
        if flag is not None:
            mp.setenv("FRAMING_STATIC_CROP_FAST_PATH", flag)
        result = render_video(
            clip,
            copy.deepcopy(plan if plan is not None else _mixed_plan()),
            out,
            copy.deepcopy(cfg),
            debug_overlay=debug_overlay,
            progress_cb=progress_cb,
            subtitle_path=subtitle_path,
        )
    return out, result


@pytest.fixture(scope="module")
def renders(binaries, tiny_clip, render_cfg, tmp_path_factory):
    root = tmp_path_factory.mktemp("static_spans_renders")
    ref_out, ref_res = _render(
        root, tiny_clip, render_cfg, flag=None, name="reference.mp4"
    )
    fast_out, fast_res = _render(root, tiny_clip, render_cfg, flag="1", name="fast.mp4")
    return {
        "root": root,
        "reference": (ref_out, ref_res),
        "fast": (fast_out, fast_res),
    }


def _decode_all(path: Path):
    cap = cv2.VideoCapture(str(path))
    assert cap.isOpened(), f"could not decode {path}"
    frames = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frames.append(frame)
    cap.release()
    return frames


def _classify(frame: np.ndarray) -> str:
    # SINGLE frames show the bright green crop band at the top; FIT_BLUR frames
    # show the darkened blurred backdrop there.
    green = float(frame[4:18, 4 : TARGET_W - 4, 1].mean())
    return "SINGLE" if green > 150.0 else "FIT_BLUR"


def _green_blue_split_row(frame: np.ndarray):
    column = frame[:120, 10 : TARGET_W - 10, 0].mean(axis=1)  # blue channel
    rows = np.where(column > 128.0)[0]
    return int(rows[0]) if len(rows) else None


def _probe_bgr(frame: np.ndarray, y0: int, y1: int, x0: int, x1: int):
    return frame[y0:y1, x0:x1, :].mean(axis=(0, 1))


def _white_pixels(frame: np.ndarray) -> int:
    band = frame[120:TARGET_H, :, :]
    return int((band.min(axis=2) > 220).sum())


def _ffprobe(binaries, path: Path) -> dict:
    res = subprocess.run(
        [
            binaries["ffprobe"], "-v", "error", "-count_frames",
            "-show_entries",
            "stream=codec_type,r_frame_rate,nb_frames,nb_read_frames,duration"
            ":format=duration",
            "-of", "json", str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(res.stdout)
    streams = data.get("streams", [])
    video = next(s for s in streams if s.get("codec_type") == "video")
    audio = [s for s in streams if s.get("codec_type") == "audio"]
    frames = video.get("nb_read_frames") or video.get("nb_frames")
    num, _, den = str(video.get("r_frame_rate", "0/1")).partition("/")
    fps = float(num) / float(den or 1) if float(den or 1) else 0.0
    return {
        "video_frames": int(frames),
        "video_duration": float(video.get("duration") or data["format"]["duration"]),
        "video_fps": fps,
        "has_audio": bool(audio),
        "audio_duration": float(audio[0].get("duration", 0.0)) if audio else 0.0,
    }


def _has_ffmpeg_filter(binaries, name: str) -> bool:
    res = subprocess.run(
        [binaries["ffmpeg"], "-hide_banner", "-filters"],
        capture_output=True,
        text=True,
    )
    for line in res.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[1] == name:
            return True
    return False


# ---------------------------------------------------------------------------
# Gate tests: FRAMING_STATIC_CROP_FAST_PATH wiring in s9_render.render_video
# ---------------------------------------------------------------------------


def test_flag_off_by_default_uses_python_renderer(renders):
    out, result = renders["reference"]
    assert out.is_file()
    assert result.get("fast_path") != "ffmpeg_static_crop"
    assert result["frames_rendered"] == N_FRAMES


def test_flag_set_to_one_enables_static_crop_fast_path(renders):
    out, result = renders["fast"]
    assert out.is_file()
    assert result.get("fast_path") == "ffmpeg_static_crop"
    assert result["frames_rendered"] == N_FRAMES


def test_flag_zero_disables_static_crop_fast_path(tmp_path, tiny_clip, render_cfg):
    out, result = _render(
        tmp_path, tiny_clip, render_cfg, flag="0", name="flag_zero.mp4"
    )
    assert out.is_file()
    assert result.get("fast_path") != "ffmpeg_static_crop"
    assert result["frames_rendered"] == N_FRAMES


def test_debug_overlay_disables_static_crop_fast_path(tmp_path, tiny_clip, render_cfg):
    out, result = _render(
        tmp_path,
        tiny_clip,
        render_cfg,
        flag="1",
        name="debug.mp4",
        debug_overlay=True,
    )
    assert out.is_file()
    assert result.get("fast_path") != "ffmpeg_static_crop"
    assert result["frames_rendered"] == N_FRAMES


def test_progress_callback_disables_static_crop_fast_path(
    tmp_path, tiny_clip, render_cfg
):
    seen = []
    out, result = _render(
        tmp_path,
        tiny_clip,
        render_cfg,
        flag="1",
        name="progress.mp4",
        progress_cb=seen.append,
    )
    assert out.is_file()
    assert result.get("fast_path") != "ffmpeg_static_crop"
    assert result["frames_rendered"] == N_FRAMES


def test_content_box_plan_stays_on_python_renderer(tmp_path, tiny_clip, render_cfg):
    plan = [_single(i, shot=0) for i in range(14)] + [
        _fit(i, content_box=[40, 10, 176, 140], shot=1) for i in range(14, N_FRAMES)
    ]
    out, result = _render(
        tmp_path,
        tiny_clip,
        render_cfg,
        flag="1",
        name="content_box.mp4",
        plan=plan,
    )
    assert out.is_file()
    assert result.get("fast_path") != "ffmpeg_static_crop"
    assert result["frames_rendered"] == N_FRAMES


def test_pure_static_single_plan_uses_fast_path(tmp_path, tiny_clip, render_cfg):
    plan = [_single(i, shot=0) for i in range(N_FRAMES)]
    out, result = _render(
        tmp_path, tiny_clip, render_cfg, flag="1", name="single_only.mp4", plan=plan
    )
    assert result.get("fast_path") == "ffmpeg_static_crop"
    assert result["frames_rendered"] == N_FRAMES
    frames = _decode_all(out)
    assert len(frames) == N_FRAMES
    assert all(_classify(f) == "SINGLE" for f in frames)
    for frame in frames:
        assert _green_blue_split_row(frame) in range(20, 29)


def test_fast_path_keeps_last_frame_when_aac_audio_ends_early(
    tmp_path, binaries, render_cfg
):
    # 24 frames at 30000/1001 = 0.800800s while AAC audio padding ends at
    # 0.800792s.  A "-shortest" graph drops frame 24; the fast path must keep
    # every decoded frame and still carry the audio stream.
    clip = tmp_path / "src24.mp4"
    if not _encode_source(binaries, clip, 24):
        pytest.skip("ffmpeg could not build 24-frame fixture")
    plan = [_single(i, shot=0) for i in range(24)]
    out, result = _render(
        tmp_path, clip, render_cfg, flag="1", name="n24.mp4", plan=plan
    )
    assert result.get("fast_path") == "ffmpeg_static_crop"
    assert result["frames_rendered"] == 24
    assert len(_decode_all(out)) == 24
    info = _ffprobe(binaries, out)
    assert info["video_frames"] == 24
    assert abs(info["video_duration"] - 24 * FPS_DEN / FPS_NUM) < 0.05
    assert info["has_audio"]
    assert all(_classify(f) == "SINGLE" for f in _decode_all(out))


# ---------------------------------------------------------------------------
# Integration: real decoded frames, geometry and span boundaries at 30000/1001
# ---------------------------------------------------------------------------


def test_fast_path_matches_reference_counts_geometry_and_boundaries(renders, binaries):
    fast_out, _ = renders["fast"]
    ref_out, _ = renders["reference"]

    fast_frames = _decode_all(fast_out)
    ref_frames = _decode_all(ref_out)
    assert len(fast_frames) == N_FRAMES
    assert len(ref_frames) == N_FRAMES
    for frame in fast_frames + ref_frames:
        assert frame.shape == (TARGET_H, TARGET_W, 3)

    # Span boundaries at fractional 30000/1001 fps: frame 8 enters FIT_BLUR and
    # frame 16 returns to the static SINGLE crop.
    fast_states = [_classify(f) for f in fast_frames]
    ref_states = [_classify(f) for f in ref_frames]
    assert fast_states == EXPECTED_STATES
    assert ref_states == EXPECTED_STATES

    info = _ffprobe(binaries, fast_out)
    assert info["video_frames"] == N_FRAMES
    assert abs(info["video_duration"] - N_FRAMES * FPS_DEN / FPS_NUM) < 0.05
    assert 29.9 <= info["video_fps"] <= 30.0
    assert info["has_audio"]
    assert info["audio_duration"] >= 0.7

    ref_info = _ffprobe(binaries, ref_out)
    assert ref_info["video_frames"] == N_FRAMES
    assert ref_info["has_audio"]

    for idx, frame in enumerate(fast_frames):
        if fast_states[idx] == "SINGLE":
            top = _probe_bgr(frame, 4, 18, 8, TARGET_W - 8)
            bottom = _probe_bgr(frame, 60, 90, 8, TARGET_W - 8)
            # green band on top, blue below (BGR probes)
            assert top[1] > 180 and top[0] < 60 and top[2] < 60, (idx, top)
            assert bottom[0] > 180 and bottom[1] < 60 and bottom[2] < 60, (idx, bottom)
            # No red from outside [92, 16, 164, 144] may leak into the crop.
            assert float(frame[0:90, :, 2].max()) < 90, idx
            # Even-integer crop boundaries: y1=16, green band 16px of 128 ->
            # split at 192 * 16 / 128 = row 24.
            split = _green_blue_split_row(frame)
            assert split is not None and EXPECTED_SPLIT_ROW - 4 <= split <= EXPECTED_SPLIT_ROW + 4, (
                idx,
                split,
            )
            ref_split = _green_blue_split_row(ref_frames[idx])
            assert ref_split is not None and abs(split - ref_split) <= 4, (
                idx,
                split,
                ref_split,
            )
            # Fast path geometry matches the Python reference render.
            ref_top = _probe_bgr(ref_frames[idx], 4, 18, 8, TARGET_W - 8)
            ref_bottom = _probe_bgr(ref_frames[idx], 60, 90, 8, TARGET_W - 8)
            assert np.abs(top - ref_top).max() < 40, (idx, top, ref_top)
            assert np.abs(bottom - ref_bottom).max() < 40, (idx, bottom, ref_bottom)
        else:
            # FIT_BLUR frames keep the darkened backdrop at the top and a
            # visible foreground in the middle band.
            top = _probe_bgr(frame, 4, 18, 8, TARGET_W - 8)
            assert top[1] < 100, (idx, top)
            assert float(frame[70:120, 20 : TARGET_W - 20, :].mean()) > 30, idx


def test_fast_path_burns_captions_without_changing_frame_count(
    tmp_path, tiny_clip, render_cfg, binaries, renders
):
    if not _has_ffmpeg_filter(binaries, "ass"):
        pytest.skip("local ffmpeg has no libass 'ass' filter")
    ass = tmp_path / "captions.ass"
    ass.write_text(ASS_CAPTIONS, encoding="utf-8")

    fast_out, fast_res = _render(
        tmp_path,
        tiny_clip,
        render_cfg,
        flag="1",
        name="fast_caps.mp4",
        subtitle_path=ass,
    )
    ref_out, _ = _render(
        tmp_path,
        tiny_clip,
        render_cfg,
        flag=None,
        name="ref_caps.mp4",
        subtitle_path=ass,
    )
    assert fast_res.get("fast_path") == "ffmpeg_static_crop"
    assert fast_res["frames_rendered"] == N_FRAMES

    fast_frames = _decode_all(fast_out)
    ref_frames = _decode_all(ref_out)
    assert len(fast_frames) == len(ref_frames) == N_FRAMES

    fast_white = sum(_white_pixels(f) for f in fast_frames)
    ref_white = sum(_white_pixels(f) for f in ref_frames)
    plain_white = sum(_white_pixels(f) for f in _decode_all(renders["fast"][0]))
    assert fast_white > 100
    assert ref_white > 100
    assert plain_white <= 10
    assert 0.5 * ref_white <= fast_white <= 2.0 * ref_white

    info = _ffprobe(binaries, fast_out)
    assert info["video_frames"] == N_FRAMES
    assert info["has_audio"]


def test_fast_path_failure_falls_back_to_opencv(binaries, tiny_clip, render_cfg, tmp_path_factory, monkeypatch):
    """A broken filter graph must never lose a clip (QC blocker B1)."""
    import framing.s9_render as s9

    root = tmp_path_factory.mktemp("static_spans_fallback")

    def boom(*args, **kwargs):
        raise s9._FastPathError("simulated graph failure")

    monkeypatch.setattr(s9, "_render_static_crop_ffmpeg_fast", boom)
    out, result = _render(root, tiny_clip, render_cfg, flag="1", name="fallback.mp4")
    assert out.is_file() and out.stat().st_size > 0
    assert result.get("fast_path") in (None, "")


def test_shot_jitter_within_tolerance_stays_one_span():
    base = _single_plan(12, crop=[92, 16, 164, 144])
    moved = copy.deepcopy(base)
    for frame in moved:
        x1, y1, x2, y2 = frame["crop"]
        frame["crop"] = [x1 + 3, y1 + 2, x2 + 3, y2 + 2]  # 3 px wobble
    spans = _plan_spans(moved)
    assert spans and len(spans) == 1


def test_shot_crop_jump_beyond_tolerance_is_rejected():
    frames = [_single(i, shot=0, crop=[92, 16, 164, 144]) for i in range(12)]
    frames[6]["crop"] = [40, 16, 164, 144]  # 52 px jump inside one shot
    assert _plan_spans(frames) is None


def test_dict_crop_format_is_accepted():
    frames = [_single(i, shot=0) for i in range(12)]
    for frame in frames:
        frame["crop"] = {"x1": 92, "y1": 16, "w": 72, "h": 128}
    spans = _plan_spans(frames)
    assert spans and spans[0]["w"] == 72 and spans[0]["h"] == 128
