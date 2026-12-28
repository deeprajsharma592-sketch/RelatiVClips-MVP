"""Build a Hyperframes project directly from the shared ``edit.json`` contract.

This is the single consumer of ``docs/AGENTIC_EDIT.md`` section 0.1 on the
motion side. The same file drives the browser preview and the final render:

* ``layout_segments`` -> timed layout layers with normalised crop keyframes and
  crossfaded transitions (single_face / stack_2 / blur_fit / facecam_stack);
* ``captions`` -> word-level captions whose entrance is dispatched by name from
  the shared preset registry;
* ``fx`` -> seeded camera moves (punch_zoom, slow_push, shake, motion_blur);
* ``sfx`` -> local sound cues with a density cap.

Nothing here invents HTML for an LLM. The output depends only on the edit, the
style and the source bytes: same inputs -> byte-identical ``index.html``.
"""

from __future__ import annotations

import hashlib
import html
import json
import math
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from string import Template
from typing import Any, Mapping, Sequence

import engine_config
from blocks import registry as blocks
from composer import media
from composer.assets import AssetLibrary, copy_source_video
from composer.presets import (
    CANVAS_H,
    CANVAS_W,
    SAFE_BOTTOM_PCT,
    caption_center_y,
    caption_safe_zone,
    resolve_fx_preset,
    punch_times,
    resolve_hero_preset,
    resolve_text_preset,
    sfx_for_fx,
    sfx_for_text_preset,
)
from composer.style import font_file, load_style

FPS_DEFAULT = 30
CLIP_NAME = "source.mp4"
TRANSITION_TYPES = ("single_face", "blur_fit", "stack_2", "stack_n", "facecam_stack")

_LAYOUT_CSS = """
  html, body {
    margin: 0; padding: 0;
    width: ${WIDTH}px; height: ${HEIGHT}px;
    overflow: hidden; background: #0d1018;
    font-family: $FONT_FAMILY, Inter, sans-serif;
  }
  #root {
    position: relative; width: ${WIDTH}px; height: ${HEIGHT}px; overflow: hidden;
    background: radial-gradient(circle at 50% 45%, #1c2232 0%, #10131c 62%, #0b0e15 100%);
  }
  #stage { position: absolute; inset: 0; transform-origin: 50% 50%; overflow: hidden; }
  .layout-seg { position: absolute; inset: 0; overflow: hidden; }
  .layout-panel { position: absolute; overflow: hidden; background: transparent; }
  .panel-inner { position: absolute; left: 0; top: 0; width: 100%; height: 100%; transform-origin: 0 0; will-change: transform; }
  .panel-video { position: absolute; left: 0; top: 0; width: 100%; height: 100%; object-fit: fill; }
  .scene-video { width: 100%; height: 100%; object-fit: contain; }
  .blur-bg { position: absolute; inset: 0; overflow: hidden; }
  .blur-bg .panel-inner {
    filter: blur(${BLUR_SIGMA}px) brightness(${BLUR_DIM});
    transform: scale(1.14);
    transform-origin: 50% 50%;
  }
  .blur-bg .panel-video { width: 100%; height: 100%; object-fit: cover; }
  .blur-fg { position: absolute; inset: 0; }
  .blur-fg .panel-video { width: 100%; height: auto; top: 50%; transform: translateY(-50%); object-fit: fill; }
  .panel-dim { position: absolute; inset: 0; background: radial-gradient(circle at 50% 40%, rgba(0,0,0,0) 35%, rgba(0,0,0,.42) 100%); }
  #hero-layer { position: absolute; inset: 0; z-index: 10; pointer-events: none; overflow: hidden; }
  #cutout-layer { position: absolute; inset: 0; z-index: 20; pointer-events: none; overflow: hidden; }
  #overlay-layer { position: absolute; inset: 0; z-index: 25; pointer-events: none; overflow: hidden; }
  .hf-callout-stage {
    position: absolute; left: 68px; right: 68px;
    display: flex; justify-content: center; align-items: center;
    pointer-events: none;
  }
  .hf-callout-inner {
    opacity: 0;
    transform-origin: 50% 50%;
    will-change: transform, opacity, filter;
  }
  .hf-callout-card {
    display: inline-flex; flex-direction: column; align-items: center;
    max-width: 920px; padding: 18px 34px; border-radius: 20px;
    text-align: center; box-shadow: 0 22px 54px rgba(0, 0, 0, 0.48);
    backdrop-filter: blur(10px);
  }
  .hf-callout-title {
    display: block; font-weight: 800; line-height: 1.06;
    letter-spacing: -0.025em;
  }
  .hf-callout-sub {
    display: block; margin-top: 8px; font-weight: 700;
    line-height: 1.15; opacity: 0.94;
  }
  .hf-gfx-stage {
    position: absolute; box-sizing: border-box; opacity: 0;
    pointer-events: none; will-change: transform, opacity;
  }
  .hf-gfx-card {
    width: 100%; height: auto; max-height: 100%; box-sizing: border-box;
    display: flex; flex-direction: column; justify-content: flex-start; gap: 14px;
    padding: 28px 34px; border-radius: 18px;
    background: #F8F6F0; color: #141519;
    border-left: 10px solid #E7B84B;
    box-shadow: 0 18px 48px rgba(0, 0, 0, 0.38);
    font-family: ${FONT_FAMILY}, Inter, sans-serif; overflow: hidden;
    will-change: transform, opacity;
  }
  .hf-gfx-title {
    font-size: 26px; font-weight: 700; letter-spacing: 0.08em;
    text-transform: uppercase; opacity: 0.62; line-height: 1.1;
  }
  .hf-gfx-item {
    display: flex; align-items: baseline; gap: 16px;
    font-size: 38px; font-weight: 700; line-height: 1.18; opacity: 0;
    will-change: transform, opacity;
  }
  .hf-gfx-num {
    font-size: 24px; opacity: 0.45; min-width: 34px;
    font-variant-numeric: tabular-nums;
  }
  .hf-gfx-stat-value {
    font-size: 88px; font-weight: 900; line-height: 0.95;
    letter-spacing: -0.03em; font-variant-numeric: tabular-nums;
  }
  .hf-gfx-stat-label { font-size: 30px; font-weight: 700; line-height: 1.15; opacity: 0.78; }
  .hf-gfx-chapter-num { font-size: 26px; font-weight: 800; letter-spacing: 0.14em; opacity: 0.5; }
  .hf-gfx-chapter-title { font-size: 44px; font-weight: 800; line-height: 1.08; }
  .hf-gfx-chapter-sub { font-size: 26px; font-weight: 600; line-height: 1.2; opacity: 0.7; }
  .hf-gfx-generic-title { font-size: 40px; font-weight: 800; line-height: 1.1; }
  .hf-gfx-generic-sub { font-size: 28px; font-weight: 600; line-height: 1.2; opacity: 0.75; }
  .hf-gfx-quiet {
    padding: 20px 26px; border-radius: 14px; background: #F8F6F0;
    border-left-width: 6px; box-shadow: 0 10px 28px rgba(0, 0, 0, 0.24);
  }
  .hf-gfx-compare-row { display: flex; align-items: stretch; gap: 18px; }
  .hf-gfx-quiet .hf-gfx-compare-row { gap: 12px; }
  .hf-gfx-compare-side {
    flex: 1; min-width: 0; padding: 16px 18px; border-radius: 10px;
    background: rgba(20, 21, 25, 0.06); will-change: transform, opacity;
  }
  .hf-gfx-quiet .hf-gfx-compare-side { padding: 12px 14px; }
  .hf-gfx-compare-side-right { background: rgba(20, 21, 25, 0.04); box-shadow: inset 0 0 0 2px #E7B84B; }
  .hf-gfx-quiet .hf-gfx-compare-side-right { box-shadow: inset 0 0 0 1px #E7B84B; }
  .hf-gfx-compare-label {
    font-size: 18px; font-weight: 700; letter-spacing: 0.08em;
    text-transform: uppercase; opacity: 0.55; line-height: 1.1;
  }
  .hf-gfx-compare-value { font-size: 30px; font-weight: 800; line-height: 1.14; margin-top: 6px; }
  .hf-gfx-quiet .hf-gfx-compare-value { font-size: 26px; }
  .hf-gfx-compare-divider {
    align-self: stretch; display: flex; align-items: center; justify-content: center;
    width: 34px; color: #E7B84B; font-size: 34px; font-weight: 900;
  }
  .hf-gfx-quiet .hf-gfx-compare-divider {
    width: 4px; border-radius: 4px; background: rgba(20, 21, 25, 0.18);
  }
  .hf-gfx-path { position: relative; display: flex; flex-direction: column; gap: 14px; padding-left: 8px; }
  .hf-gfx-quiet .hf-gfx-path { gap: 10px; padding-left: 4px; }
  .hf-gfx-path::before {
    content: ""; position: absolute; left: 25px; top: 18px; bottom: 18px;
    width: 3px; border-radius: 2px; background: rgba(20, 21, 25, 0.16);
  }
  .hf-gfx-quiet .hf-gfx-path::before { display: none; }
  .hf-gfx-step {
    display: flex; align-items: center; gap: 14px; opacity: 0;
    will-change: transform, opacity; position: relative; z-index: 1;
  }
  .hf-gfx-step-node {
    display: flex; align-items: center; justify-content: center;
    width: 36px; height: 36px; border-radius: 50%;
    background: #E7B84B; color: #141519; font-size: 19px; font-weight: 800;
    font-variant-numeric: tabular-nums; flex-shrink: 0;
  }
  .hf-gfx-quiet .hf-gfx-step-node { width: 28px; height: 28px; font-size: 16px; }
  .hf-gfx-step-label { font-size: 36px; font-weight: 700; line-height: 1.16; }
  .hf-gfx-quiet .hf-gfx-step-label { font-size: 30px; }
  .hf-gfx-magnifier { display: flex; align-items: center; gap: 20px; width: 100%; }
  .hf-gfx-quiet .hf-gfx-magnifier { gap: 14px; }
  .hf-gfx-magnifier-lens {
    position: relative; flex: 0 0 44%; align-self: stretch; min-height: 150px;
    border-radius: 12px; overflow: hidden; background: #10131c;
    box-shadow: inset 0 0 0 4px #E7B84B; will-change: transform, opacity;
  }
  .hf-gfx-quiet .hf-gfx-magnifier-lens { box-shadow: inset 0 0 0 2px #E7B84B; }
  .hf-gfx-magnifier-img { position: absolute; object-fit: cover; max-width: none; }
  .hf-gfx-magnifier-cross {
    position: absolute; inset: 12px; border: 2px solid #E7B84B; border-radius: 8px; opacity: 0.85;
    background:
      linear-gradient(#E7B84B, #E7B84B) center / 2px 100% no-repeat,
      linear-gradient(#E7B84B, #E7B84B) center / 100% 2px no-repeat;
  }
  .hf-gfx-magnifier-tag {
    position: absolute; top: 8px; left: 10px; padding: 3px 7px; border-radius: 4px;
    background: rgba(16, 19, 28, 0.78); color: #FAF8F3; font-size: 13px;
    font-weight: 800; letter-spacing: 0.1em;
  }
  .hf-gfx-magnifier-copy { flex: 1; min-width: 0; }
  .hf-gfx-magnifier-kicker {
    font-size: 15px; font-weight: 700; letter-spacing: 0.12em;
    text-transform: uppercase; opacity: 0.52; line-height: 1.1;
  }
  .hf-gfx-magnifier-label { font-size: 30px; font-weight: 800; line-height: 1.12; margin-top: 6px; }
  .hf-gfx-quiet .hf-gfx-magnifier-label { font-size: 26px; }
  .hf-gfx-magnifier-detail {
    font-size: 24px; font-weight: 600; line-height: 1.2; opacity: 0.74; margin-top: 6px;
  }
  .hf-gfx-quiet .hf-gfx-magnifier-detail { font-size: 21px; opacity: 0.62; }
  .hero-word { position: absolute; inset: 0; display: flex; align-items: flex-start; justify-content: center; }
  .hero-word-in { position: absolute; display: flex; justify-content: center; transform-origin: 50% 50%; will-change: transform, opacity, filter; }
  .hero-word-text { display: block; white-space: nowrap; line-height: .82; text-align: center; will-change: transform; }
  .hero-cutout { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: fill; filter: drop-shadow($SUBJECT_SHADOW); }
  .demo-bg {
    position: absolute; inset: 0;
    background:
      radial-gradient(circle at 50% 28%, rgba(73,103,232,.30), rgba(12,12,14,.98) 62%),
      linear-gradient(180deg, #111318, #050506);
  }
  .demo-grid {
    position: absolute; inset: 0; opacity: .22;
    background-image: linear-gradient(rgba(255,255,255,.08) 1px, transparent 1px),
                      linear-gradient(90deg, rgba(255,255,255,.08) 1px, transparent 1px);
    background-size: 90px 90px;
  }
  #cap-layer { position: absolute; inset: 0; z-index: 30; pointer-events: none; }
  .hf-cap {
    position: absolute; left: 0; right: 0;
    display: flex; justify-content: center; align-items: center;
    pointer-events: none;
  }
  .hf-cap-inner {
    display: flex; flex-wrap: wrap; gap: 0.34em;
    justify-content: center; align-items: baseline;
    text-align: center; transform-origin: 50% 50%;
    line-height: $LINE_HEIGHT;
    letter-spacing: $LETTER_SPACING;
    max-width: ${CAP_MAX_WIDTH}px;
    font-weight: $FONT_WEIGHT;
  }
  .hf-cap-w {
    display: inline-block; color: $TEXT_FILL; padding: 0 0.04em;
    -webkit-text-stroke: ${STROKE_WIDTH}px $STROKE_COLOR;
    paint-order: stroke fill;
    text-shadow: $TEXT_SHADOW;
    will-change: transform, opacity;
  }
  .audio-carrier { position: absolute; inset: 0; width: 100%; height: 100%; opacity: 0; pointer-events: none; }
"""

_INDEX = Template(
    """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=$WIDTH, height=$HEIGHT" />
  <title>$CLIP_ID</title>
  <style>
@font-face {
  font-family: "$FONT_FAMILY";
  src: url("$FONT_SRC") format("truetype");
  font-weight: $FONT_WEIGHT;
  font-style: normal;
}
$LAYOUT_CSS
  </style>
</head>
<body>
  <div id="root"
       data-composition-id="main"
       data-start="0"
       data-duration="$DURATION"
       data-width="$WIDTH"
       data-height="$HEIGHT"
       data-fps="$FPS">
    $CAMERA_OPEN
    <div id="stage">
$LAYOUT_HTML
      <div id="hero-layer">
$HERO_HTML
      </div>
      <div id="cutout-layer">
$CUTOUT_HTML
      </div>
    </div>
    $CAMERA_CLOSE
    $PREMIUM_HTML
    <div id="overlay-layer">
$OVERLAY_HTML
    </div>
    <div id="cap-layer">
$CAPTION_HTML
    </div>
$AUDIO_HTML
  </div>
  <script src="$GSAP_SRC"></script>
  <script>
    window.__timelines = window.__timelines || {};
    window.HF_BLOCKS = window.HF_BLOCKS || {};
$ANIM_JS

    var tl = gsap.timeline({ paused: true });
$TIMELINE_JS
    window.__timelines["main"] = tl;
  </script>
</body>
</html>
"""
)


@dataclass
class EditProjectResult:
    ok: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    project_dir: str = ""
    html_path: str = ""
    duration_s: float = 0.0
    fps: int = FPS_DEFAULT
    style_name: str = ""
    layout_segments: int = 0
    caption_groups: int = 0
    fx_count: int = 0
    sfx_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "errors": self.errors,
            "warnings": self.warnings,
            "project_dir": self.project_dir,
            "html_path": self.html_path,
            "duration_s": round(self.duration_s, 3),
            "fps": self.fps,
            "style_name": self.style_name,
            "layout_segments": self.layout_segments,
            "caption_groups": self.caption_groups,
            "fx_count": self.fx_count,
            "sfx_count": self.sfx_count,
        }


def _num(value: float, digits: int = 3) -> str:
    return f"{round(float(value), digits):g}"


def _esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def _as_list(value: Any) -> list[Any]:
    return list(value) if isinstance(value, (list, tuple)) else []


def edit_sha(edit: Mapping[str, Any]) -> str:
    payload = json.dumps(edit, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def _duration(edit: Mapping[str, Any], duration_s: float | None) -> float:
    if duration_s and duration_s > 0:
        return float(duration_s)
    try:
        value = float(edit.get("duration") or 0)
        if value > 0:
            return value
    except (TypeError, ValueError):
        pass
    ends: list[float] = []
    for seg in _as_list(edit.get("layout_segments")):
        try:
            ends.append(float(seg.get("t1")))
        except (TypeError, ValueError, AttributeError):
            continue
    for cap in _as_list(edit.get("captions")):
        try:
            ends.append(float(cap.get("t1")))
        except (TypeError, ValueError, AttributeError):
            continue
    return max(ends) if ends else 1.0


def _normalise_segments(
    edit: Mapping[str, Any], duration: float
) -> tuple[list[dict[str, Any]], list[str]]:
    warnings: list[str] = []
    raw = [s for s in _as_list(edit.get("layout_segments")) if isinstance(s, Mapping)]
    segments: list[dict[str, Any]] = []
    for index, seg in enumerate(raw):
        try:
            t0 = float(seg.get("t0", 0.0))
            t1 = float(seg.get("t1", t0 + 0.1))
        except (TypeError, ValueError):
            warnings.append(f"layout_segments[{index}]: non-numeric bounds skipped")
            continue
        t0 = max(0.0, min(duration, t0))
        t1 = max(t0 + 0.05, min(duration, t1))
        kind = str(seg.get("type") or "single_face")
        if kind not in TRANSITION_TYPES:
            warnings.append(f"layout_segments[{index}]: unknown type '{kind}' -> blur_fit")
            kind = "blur_fit"
        segments.append({"t0": t0, "t1": t1, "type": kind, "crops": _as_list(seg.get("crops")), "scene": seg.get("scene")})

    segments.sort(key=lambda s: (s["t0"], s["t1"]))
    if not segments:
        warnings.append("layout_segments: empty; using single_face for the whole clip")
        return [
            {
                "t0": 0.0,
                "t1": duration,
                "type": "single_face",
                "crops": [{"track_id": 1, "keyframes": [_full_crop()]}],
            }
        ], warnings

    # Gap-free, non-overlapping coverage: the earlier segment wins at a boundary.
    if segments[0]["t0"] > 0:
        segments.insert(
            0,
            {
                "t0": 0.0,
                "t1": segments[0]["t0"],
                "type": "single_face",
                "crops": [{"track_id": 1, "keyframes": [_full_crop()]}],
            },
        )
    fixed: list[dict[str, Any]] = []
    for index, seg in enumerate(segments):
        if fixed and seg["t0"] < fixed[-1]["t1"] - 1e-6:
            warnings.append(
                f"layout_segments[{index}]: overlaps the previous segment; trimmed to start at {fixed[-1]['t1']:.3f}s"
            )
            seg = {**seg, "t0": fixed[-1]["t1"]}
        if seg["t1"] <= seg["t0"]:
            continue
        fixed.append(seg)
    if fixed and fixed[-1]["t1"] < duration - 1e-6:
        fixed.append(
            {
                "t0": fixed[-1]["t1"],
                "t1": duration,
                "type": fixed[-1]["type"],
                "crops": fixed[-1]["crops"],
                "scene": fixed[-1].get("scene"),
            }
        )
    return fixed, warnings


def _full_crop() -> dict[str, Any]:
    return {"t": 0.0, "x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0}


def _keyframes(crop: Mapping[str, Any], fallback: Sequence[float]) -> list[dict[str, float]]:
    frames: list[dict[str, float]] = []
    for item in _as_list(crop.get("keyframes")):
        if not isinstance(item, Mapping):
            continue
        try:
            frames.append(
                {
                    "t": float(item.get("t", 0.0)),
                    "x": max(0.0, min(1.0, float(item.get("x", fallback[0])))),
                    "y": max(0.0, min(1.0, float(item.get("y", fallback[1])))),
                    "w": max(0.01, min(1.0, float(item.get("w", fallback[2])))),
                    "h": max(0.01, min(1.0, float(item.get("h", fallback[3])))),
                }
            )
        except (TypeError, ValueError):
            continue
    frames.sort(key=lambda f: f["t"])
    if not frames:
        frames.append({"t": 0.0, "x": fallback[0], "y": fallback[1], "w": fallback[2], "h": fallback[3]})
    return frames


def _panel_scale(panel_w: float, panel_h: float, src_w: float, src_h: float, frame: Mapping[str, float]) -> float:
    """Display scale for a crop, capped so the video layer stays <=4096 px."""
    w = max(0.01, float(frame["w"]))
    return min(
        panel_w / max(1.0, w * src_w),
        4096.0 / max(1.0, src_w),
        4096.0 / max(1.0, src_h),
    )


def _panel_transform(
    frame: Mapping[str, float],
    base: Mapping[str, float],
    panel_w: float,
    panel_h: float,
    src_w: float,
    src_h: float,
) -> tuple[float, float, float]:
    """Map a normalised crop onto a panel with the full source as the layer.

    The video element is the full source at ``k0`` px per source pixel (chosen
    from the first keyframe), then scaled/translated per keyframe. ``k`` is
    capped so the layer never exceeds Chrome's 4096 px texture limit; a larger
    layer paints black. Crops that would exceed the cap leave a small centred
    gap instead of failing.
    """
    k0 = _panel_scale(panel_w, panel_h, src_w, src_h, base)
    k = _panel_scale(panel_w, panel_h, src_w, src_h, frame)
    scale = k / max(1e-6, k0)
    w = max(0.01, float(frame["w"]))
    h = max(0.01, float(frame["h"]))
    disp_w = w * src_w * k
    disp_h = h * src_h * k
    tx = -float(frame["x"]) * src_w * k + (panel_w - disp_w) / 2.0
    ty = -float(frame["y"]) * src_h * k + (panel_h - disp_h) / 2.0
    return tx, ty, scale


def _panel_dims(kind: str, panel_index: int, role: str) -> tuple[float, float]:
    if role == "corner":
        return CANVAS_W * 0.33, CANVAS_H * 0.26
    if role in {"scene_top_crop", "scene_bottom_crop"}:
        return CANVAS_W, CANVAS_H / 2.0
    if kind == "stack_2" or role in {
        "scene_top",
        "scene_bottom",
        "facecam_top",
        "facecam_bottom",
    }:
        return CANVAS_W, CANVAS_H / 2.0
    return CANVAS_W, CANVAS_H


def _panel_html(
    *,
    seg_index: int,
    panel_index: int,
    crop: Mapping[str, Any],
    kind: str,
    video_src: str | None,
    style: Mapping[str, Any],
    fallback: Sequence[float],
    role: str = "main",
    rect: tuple[int, int, int, int] | None = None,
    video_duration: float = 0.0,
    video_start: float = 0.0,
    src_w: float = CANVAS_W,
    src_h: float = CANVAS_H,
) -> str:
    ident = f"seg-{seg_index}-p{panel_index}"
    if rect:
        x, y, w, h = rect
        panel_style = f"left:{x}px; top:{y}px; width:{w}px; height:{h}px;"
    elif role == "corner":
        panel_style = "right:4.4%; bottom:26%; width:33%; height:26%; border-radius:16px; box-shadow:0 18px 48px rgba(0,0,0,.55);"
    elif role in {"scene_top", "scene_bottom", "scene_top_crop", "scene_bottom_crop", "facecam_top", "facecam_bottom"}:
        top = "0" if role.startswith("scene_top") or role.endswith("_top") else "50%"
        panel_style = f"left:0; top:{top}; width:100%; height:50%;"
    elif role.startswith("blur-fg-crop:"):
        _, dims = role.split(":", 1)
        fg_w_str, fg_h_str = dims.split("x", 1)
        fg_w_px, fg_h_px = int(fg_w_str), int(fg_h_str)
        fg_left = max(0, (CANVAS_W - fg_w_px) // 2)
        fg_top = max(0, (CANVAS_H - fg_h_px) // 2)
        panel_style = (
            f"left:{fg_left}px; top:{fg_top}px; width:{fg_w_px}px; height:{fg_h_px}px; "
            "border-radius:16px; box-shadow:0 24px 60px rgba(0,0,0,.55);"
        )
    elif kind == "stack_2" and panel_index == 0:
        panel_style = "left:0; top:0; width:100%; height:50%;"
    elif kind == "stack_2" and panel_index == 1:
        panel_style = "left:0; top:50%; width:100%; height:50%;"
    else:
        panel_style = "inset:0; width:100%; height:100%;"

    # HyperFrames times the media element itself, never a wrapper. Each panel
    # video is the timed .clip; .panel-inner only carries the crop transform.
    scene_roles = {"scene_top", "scene_bottom"}
    video_class = "clip panel-video scene-video" if role in scene_roles else "clip panel-video"
    video_style = ""
    if role not in scene_roles and role not in {"blur-bg", "blur-fg"}:
        base = _keyframes(crop, fallback)[0]
        if role.startswith("blur-fg-crop:"):
            _, dims = role.split(":", 1)
            fg_w_s, fg_h_s = dims.split("x", 1)
            base_pw, base_ph = float(fg_w_s), float(fg_h_s)
        else:
            base_pw, base_ph = rect[2:] if rect else _panel_dims(kind, panel_index, role)
        k0 = _panel_scale(base_pw, base_ph, src_w, src_h, base)
        video_style = f' style="width:{_num(src_w * k0)}px;height:{_num(src_h * k0)}px"'
    if video_src:
        panel_video_src = video_src if panel_index == 0 else f"{video_src}#panel={panel_index}"
        media_start_attr = f' data-media-start="{_num(video_start)}"' if video_start > 0 else ""
        video = (
            f'<video id="{ident}-video" class="{video_class}"{video_style} src="{_esc(panel_video_src)}" '
            f'data-start="{_num(video_start)}"{media_start_attr} data-duration="{_num(video_duration)}" '
            f'muted playsinline></video>'
        )
    else:
        video = (
            f'<div id="{ident}-video" class="{video_class} demo-bg"{video_style} '
            f'data-start="{_num(video_start)}" data-duration="{_num(video_duration)}">'
            f'<div class="demo-grid"></div></div>'
        )

    if role == "blur-bg":
        inner = f'<div class="blur-bg"><div class="panel-inner" id="{ident}-in">{video}</div></div>'
        return (
            f'<div class="layout-panel" style="{panel_style}">{inner}'
            f'<div class="panel-dim"></div></div>'
        )
    if role == "blur-fg":
        inner = f'<div class="blur-fg"><div class="panel-inner" id="{ident}-in">{video}</div></div>'
        return (
            f'<div class="layout-panel" style="{panel_style}">{inner}</div>'
        )
    inner = f'<div class="panel-inner" id="{ident}-in">{video}</div>'
    return f'<div class="layout-panel" style="{panel_style}">{inner}</div>'


def _balanced_rows(seg, src_w, src_h):
    # The frozen document stores normalized windows. Equal rows have a
    # 1.6875 first crop aspect, versus 1.125 for a featured panel.
    crops = _as_list(seg.get("crops"))
    if seg.get("type") != "stack_n" or seg.get("scene") or len(crops) != 3:
        return False
    first = (_as_list(crops[0].get("keyframes")) or [{}])[0]
    return float(first.get("w") or 0) * src_w > 1.4 * float(first.get("h") or 1) * src_h


def _layout_segment_html(
    index: int,
    seg: Mapping[str, Any],
    *,
    duration: float,
    video_src: str | None,
    style: Mapping[str, Any],
    fade: float,
    extend: bool = False,
    src_w: float = CANVAS_W,
    src_h: float = CANVAS_H,
) -> tuple[str, list[dict[str, Any]]]:
    kind = str(seg["type"])
    t0, t1 = float(seg["t0"]), float(seg["t1"])
    clip_duration = max(0.1, t1 - t0 + (fade if extend else 0.0))
    crops = _as_list(seg.get("crops"))
    crop0 = crops[0] if crops and isinstance(crops[0], Mapping) else {"keyframes": [_full_crop()]}
    crop1 = crops[1] if len(crops) > 1 and isinstance(crops[1], Mapping) else crop0
    panels: list[str] = []
    panel_meta: list[dict[str, Any]] = []

    rects = []
    if kind == "stack_n":
        from framing.grid import panel_rects
        scene = seg.get("scene") or {}
        height = round(CANVAS_H * (scene.get("height_frac") or 0.3164)) if scene else 0
        pos = scene.get("position", "top")
        balanced = _balanced_rows(seg, src_w, src_h)
        rects = panel_rects(len(crops), CANVAS_W, CANVAS_H, height, pos, balanced=balanced, host_rows=bool(scene.get("crop")))
        specs = [(crop, "main", (0.0, 0.0, 1.0, 1.0)) for crop in crops]
        if scene:
            rects.append((0, 0 if pos == "top" else CANVAS_H - height, CANVAS_W, height))
            if scene.get("host_strip"):
                from framing.grid import reaction_rects
                keys = [crop["keyframes"][0] for crop in crops]
                windows = [(k["w"] * src_w, k["h"] * src_h) for k in keys]
                rects = reaction_rects(CANVAS_W, CANVAS_H, pos, windows, height)
            inset = scene.get("crop")
            role = "scene_" + pos + ("_crop" if inset else "")
            specs.append(({"keyframes": [inset or _full_crop()]}, role, (0.0, 0.0, 1.0, 1.0)))
    elif kind == "stack_2":
        specs = [(crop0, "main", (0.0, 0.0, 1.0, 1.0)), (crop1, "main", (0.0, 0.0, 1.0, 1.0))]
    elif kind == "facecam_stack":
        # Agent 1 emits one tracked facecrop plus a scene panel, with the
        # placement in `scene.position`. Legacy documents emitted two crops
        # (full scene + corner overlay); keep that shape working too.
        scene_cfg = seg.get("scene") if isinstance(seg.get("scene"), Mapping) else {}
        scene_position = str((scene_cfg or {}).get("position") or "top")
        scene_crop_kf = (scene_cfg or {}).get("crop")
        has_tight_scene = (
            isinstance(scene_crop_kf, Mapping)
            and (float(scene_crop_kf.get("w", 1.0)) < 0.96 or float(scene_crop_kf.get("h", 1.0)) < 0.96)
        )
        full = {"keyframes": [dict(scene_crop_kf)]} if has_tight_scene else {"keyframes": [_full_crop()]}
        scene_role_top = "scene_top_crop" if has_tight_scene else "scene_top"
        scene_role_bot = "scene_bottom_crop" if has_tight_scene else "scene_bottom"
        if len(crops) == 1 and scene_cfg.get("height_frac"):
            height = round(CANVAS_H * scene_cfg["height_frac"])
            first_h = CANVAS_H - height if scene_position == "bottom" else height
            rects = [(0, 0, CANVAS_W, first_h), (0, first_h, CANVAS_W, CANVAS_H - first_h)]
        if len(crops) >= 2:
            specs = [(crop0, "main", (0.0, 0.0, 1.0, 1.0)), (crop1, "corner", (0.63, 0.07, 0.30, 0.30))]
        elif scene_position == "bottom":
            specs = [(crop0, "facecam_top", (0.0, 0.0, 1.0, 1.0)), (full, scene_role_bot, (0.0, 0.0, 1.0, 1.0))]
        else:
            specs = [(full, scene_role_top, (0.0, 0.0, 1.0, 1.0)), (crop0, "facecam_bottom", (0.0, 0.0, 1.0, 1.0))]
    elif kind == "blur_fit":
        fg_crop = crop0 if crops else crop0
        base_fg = _keyframes(fg_crop, (0.0, 0.0, 1.0, 1.0))[0]
        tight_fg = base_fg["w"] < 0.96 or base_fg["h"] < 0.96
        panels.append(
            _panel_html(
                seg_index=index, panel_index=0, crop=fg_crop, kind=kind,
                video_src=video_src, style=style, fallback=(0.0, 0.0, 1.0, 1.0), role="blur-bg", video_duration=clip_duration, video_start=t0, src_w=src_w, src_h=src_h,
            )
        )
        if tight_fg:
            pix_w = max(1.0, base_fg["w"] * src_w)
            pix_h = max(1.0, base_fg["h"] * src_h)
            scale_fg = min(CANVAS_W / pix_w, (CANVAS_H * 0.72) / pix_h)
            fg_w = max(2, int(round(pix_w * scale_fg)))
            fg_h = max(2, int(round(pix_h * scale_fg)))
            fg_role = f"blur-fg-crop:{fg_w}x{fg_h}"
            panels.append(
                _panel_html(
                    seg_index=index, panel_index=1, crop=fg_crop, kind=kind,
                    video_src=video_src, style=style, fallback=(0.0, 0.0, 1.0, 1.0), role=fg_role, video_duration=clip_duration, video_start=t0, src_w=src_w, src_h=src_h,
                )
            )
            fg_kfs = _keyframes(fg_crop, (0.0, 0.0, 1.0, 1.0))
            panel_meta.append({"id": f"seg-{index}-p1-in", "panel": 1, "keyframes": fg_kfs, "base": fg_kfs[0], "w": fg_w, "h": fg_h, "src_w": src_w, "src_h": src_h, "full": False})
        else:
            panels.append(
                _panel_html(
                    seg_index=index, panel_index=1, crop=fg_crop, kind=kind,
                    video_src=video_src, style=style, fallback=(0.0, 0.0, 1.0, 1.0), role="blur-fg", video_duration=clip_duration, video_start=t0, src_w=src_w, src_h=src_h,
                )
            )
            panel_meta.append({"id": f"seg-{index}-p1-in", "panel": 1, "keyframes": _keyframes(fg_crop, (0, 0, 1, 1)), "w": CANVAS_W, "h": CANVAS_H, "src_w": src_w, "src_h": src_h, "full": True})
        specs = []
    else:
        specs = [(crop0, "main", (0.0, 0.0, 1.0, 1.0))]

    for panel_index, (crop, role, fallback) in enumerate(specs):
        rect = rects[panel_index] if rects else None
        panels.append(
            _panel_html(
                seg_index=index, panel_index=panel_index, crop=crop, kind=kind, rect=rect,
                video_src=video_src, style=style, fallback=fallback, role=role, video_duration=clip_duration, video_start=t0, src_w=src_w, src_h=src_h,
            )
        )
        panel_meta.append(
            {
                "id": f"seg-{index}-p{panel_index}-in",
                "panel": panel_index,
                "keyframes": _keyframes(crop, fallback),
                "w": rect[2] if rect else _panel_dims(kind, panel_index, role)[0],
                "h": rect[3] if rect else _panel_dims(kind, panel_index, role)[1],
                "src_w": src_w,
                "src_h": src_h,
                "base": _keyframes(crop, fallback)[0],
                "full": role in {"scene_top", "scene_bottom"},
            }
        )

    html_out = (
        f'<div id="layout-{index}" class="layout-seg">'
        + "".join(panels)
        + "</div>"
    )
    return html_out, panel_meta


def _fit_font_size(style: Mapping[str, Any], words: Sequence[Mapping[str, Any]]) -> int:
    size = float((style.get("font") or {}).get("size") or 104)
    max_chars = int(((style.get("words_per_group") or {}).get("max_chars") or 18))
    text = " ".join(str(w.get("w") or "") for w in words)
    if len(text) > max_chars and text:
        size *= max(0.62, max_chars / float(len(text)))
    zone = caption_safe_zone(style)
    max_size = max(36.0, zone.height * 0.28)
    return int(round(min(size, max_size)))


_CAP_MIN_DUR_S = 0.14
_CAP_MIN_GAP_S = 0.010


def _deoverlap_captions(raw_captions: Sequence[Any], duration: float) -> list[dict[str, Any]]:
    """Return time-ordered caption copies guaranteed never to overlap on screen."""
    cleaned: list[dict[str, Any]] = []
    for raw in raw_captions:
        if not isinstance(raw, Mapping):
            continue
        words_raw = [dict(w) for w in _as_list(raw.get("words")) if isinstance(w, Mapping) and str(w.get("w") or "").strip()]
        if not words_raw:
            continue
        t0 = max(0.0, float(raw.get("t0", words_raw[0].get("t0", 0.0))))
        t1 = max(t0 + 0.02, float(raw.get("t1", words_raw[-1].get("t1", t0 + 0.4))))
        if duration > 0:
            t0 = min(t0, max(0.0, duration - 0.04))
            t1 = min(max(t0 + 0.02, t1), duration)
        item = dict(raw)
        item["t0"] = round(t0, 3)
        item["t1"] = round(t1, 3)
        item["words"] = words_raw
        cleaned.append(item)

    cleaned.sort(key=lambda c: (float(c["t0"]), float(c["t1"])))
    for i in range(1, len(cleaned)):
        prev = cleaned[i - 1]
        curr = cleaned[i]
        if float(curr["t0"]) < float(prev["t1"]) + _CAP_MIN_GAP_S:
            # Prefer trimming prev's tail back before shifting curr later.
            trimmed_prev = max(float(prev["t0"]) + _CAP_MIN_DUR_S, float(curr["t0"]) - _CAP_MIN_GAP_S)
            if trimmed_prev < float(prev["t1"]):
                prev["t1"] = round(trimmed_prev, 3)
            if float(curr["t0"]) < float(prev["t1"]) + _CAP_MIN_GAP_S:
                new_t0 = round(float(prev["t1"]) + _CAP_MIN_GAP_S, 3)
                curr["t0"] = new_t0
                if float(curr["t1"]) < new_t0 + _CAP_MIN_DUR_S:
                    curr["t1"] = round(min(max(duration, new_t0 + _CAP_MIN_DUR_S), new_t0 + _CAP_MIN_DUR_S), 3)

    # Keep word timings inside their owning caption span and non-decreasing.
    for item in cleaned:
        t0 = float(item["t0"])
        t1 = max(t0 + 0.02, float(item["t1"]))
        cursor = t0
        fixed_words: list[dict[str, Any]] = []
        for w in item["words"]:
            wt0 = max(cursor, min(float(w.get("t0", t0)), t1 - 0.01))
            wt1 = max(wt0 + 0.01, min(float(w.get("t1", t1)), t1))
            w_copy = dict(w)
            w_copy["t0"] = round(wt0, 3)
            w_copy["t1"] = round(wt1, 3)
            fixed_words.append(w_copy)
            cursor = wt1
        item["words"] = fixed_words
    return cleaned


def _iter_scene_nodes(nodes: Any) -> list[Mapping[str, Any]]:
    """Flatten V2 scene nodes (including nested group children) in paint order."""
    out: list[Mapping[str, Any]] = []
    for node in _as_list(nodes):
        if not isinstance(node, Mapping):
            continue
        out.append(node)
        children = node.get("children")
        if isinstance(children, (list, tuple)):
            out.extend(_iter_scene_nodes(children))
    return out


def _overlay_html_and_js(
    overlays: Sequence[Mapping[str, Any]],
    *,
    resolved_style: Mapping[str, Any],
    duration: float,
    hero_windows: Sequence[tuple[float, float]],
    occupied_windows: Sequence[tuple[float, float]] = (),
) -> tuple[list[str], list[str], list[tuple[float, float]]]:
    """Render safe, non-overlapping motion-graphic hook/callout cards into #overlay-layer."""
    parts: list[str] = []
    tweens: list[str] = []
    accepted_windows: list[tuple[float, float]] = list(occupied_windows)
    colors = list((resolved_style.get("emphasis") or {}).get("colors") or ["#FFE600", "#38BDF8"])
    font_family = str((resolved_style.get("font") or {}).get("family", "Montserrat"))
    font_weight = int((resolved_style.get("font") or {}).get("weight", 800))

    items = [o for o in overlays if isinstance(o, Mapping) and str(o.get("text") or "").strip()]
    items.sort(key=lambda o: float(o.get("t0", 0.0)))

    for raw in items:
        t0 = max(0.0, float(raw.get("t0", 0.0)))
        t1 = min(duration, max(t0 + 0.6, float(raw.get("t1", t0 + 2.2))))
        if t1 - t0 < 0.45 or t0 >= duration - 0.15:
            continue
        if any(t0 < h_end and h_start < t1 for h_start, h_end in hero_windows):
            continue
        if any(t0 < w_end + 0.15 and w_start - 0.15 < t1 for w_start, w_end in accepted_windows):
            continue

        idx = len(parts)
        oid = f"ov-{idx}"
        text = str(raw.get("text") or "").strip()
        subtext = str(raw.get("subtext") or "").strip()
        kind = str(raw.get("kind") or "beat_callout")
        y_pct = max(11.0, min(48.0, float(raw.get("y_pct", 15.5 if kind == "hook_title" else 22.0))))
        accent = str(raw.get("accent_color") or colors[idx % len(colors)] or "#FFE600")
        theme = str(raw.get("theme") or ("solid_accent" if kind == "stat_callout" else "dark_glass"))
        title_size = int(raw.get("font_size") or (68 if kind == "hook_title" else 60))
        title_size = max(54, min(92, title_size))
        sub_size = max(42, min(56, int(round(title_size * 0.68))))

        if theme == "solid_accent":
            card_style = f"background:{_esc(accent)};color:#111318;border:2px solid rgba(17,19,24,0.18);"
            title_color = "#111318"
            sub_color = "#1E293B"
        elif theme == "light_clean":
            card_style = f"background:rgba(248,250,252,0.95);color:#0F172A;border-left:10px solid {_esc(accent)};"
            title_color = "#0F172A"
            sub_color = "#1E293B"
        else:
            card_style = f"background:rgba(15,20,32,0.88);color:#FFFFFF;border:2px solid {_esc(accent)};"
            title_color = "#FFFFFF"
            sub_color = accent

        sub_html = (
            f'<span class="hf-callout-sub" style="font-size:{sub_size}px;color:{_esc(sub_color)};">{_esc(subtext)}</span>'
            if subtext
            else ""
        )
        parts.append(
            f'<div id="{oid}" class="clip hf-callout-stage" data-start="{_num(t0)}" data-duration="{_num(t1 - t0)}" '
            f'style="top:{_num(y_pct, 2)}%;">'
            f'<div id="{oid}-in" class="hf-callout-inner">'
            f'<div class="hf-callout-card" style="{card_style}font-family:{_esc(font_family)},Inter,sans-serif;">'
            f'<span class="hf-callout-title" style="font-size:{title_size}px;font-weight:{font_weight};color:{_esc(title_color)};">{_esc(text)}</span>'
            f'{sub_html}'
            f'</div></div></div>'
        )
        preset = resolve_text_preset(str(raw.get("anim") or ("swipe_down" if kind == "hook_title" else "swipe_up")))
        span = t1 - t0
        incoming = min(float(preset.in_dur), max(0.14, span * 0.32))
        outgoing = min(float(preset.out_dur), max(0.12, span * 0.22))
        target = json.dumps(f"#{oid}-in")
        from_state = dict(preset.enter)
        exit_state = {**dict(preset.exit), "duration": round(outgoing, 3), "ease": "power2.in"}
        tweens.append(f"tl.set({target}, {{opacity: 0}}, 0);")
        tweens.append(
            f"tl.fromTo({target}, {json.dumps(from_state, sort_keys=True)}, "
            f"{{opacity:1,x:0,y:0,scale:1,filter:'blur(0px)',duration:{_num(incoming)},ease:{json.dumps(preset.ease)},immediateRender:false}}, {_num(t0)});"
        )
        tweens.append(
            f"tl.to({target}, {json.dumps(exit_state, sort_keys=True)}, {_num(max(t0 + incoming, t1 - outgoing))});"
        )
        tweens.append(f"tl.set({target}, {{opacity: 0}}, {_num(min(duration, t1 + 0.005))});")
        accepted_windows.append((t0, t1))

    return parts, tweens, accepted_windows


def _normalise_graphic_rect(
    raw: Any, fallback: tuple[float, float, float, float]
) -> tuple[float, float, float, float]:
    if not isinstance(raw, Mapping):
        return fallback
    try:
        x = max(0.0, min(1.0, float(raw.get("x", fallback[0]))))
        y = max(0.0, min(1.0, float(raw.get("y", fallback[1]))))
        w = max(0.02, min(1.0 - x, float(raw.get("w", fallback[2]))))
        h = max(0.02, min(1.0 - y, float(raw.get("h", fallback[3]))))
    except (TypeError, ValueError):
        return fallback
    return (x, y, w, h)


def _rect_overlap_area(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    ox = max(0.0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]))
    oy = max(0.0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))
    return ox * oy


def _magnifier_geometry(
    box: tuple[float, float, float, float], raw: Mapping[str, Any], slots: Mapping[str, Any]
) -> tuple[tuple[float, float, float, float], str, tuple[float, float, float, float], bool]:
    """Return (box, asset, region, avoids_control) for gfx_screen_magnifier.

    Mirrors ``graphicMagnifierLayout`` in the browser/Remotion renderers so the
    lens frame never covers the demonstrated control.
    """
    nested = raw.get("magnifier") if isinstance(raw.get("magnifier"), Mapping) else {}
    control_raw = raw.get("control") if isinstance(raw.get("control"), Mapping) else nested.get("control")
    region_raw = raw.get("region") if isinstance(raw.get("region"), Mapping) else nested.get("region")
    region = _normalise_graphic_rect(region_raw, (0.1, 0.1, 0.8, 0.8))
    asset = str(
        raw.get("asset")
        or nested.get("asset")
        or nested.get("src")
        or slots.get("source")
        or ""
    ).strip()
    if not isinstance(control_raw, Mapping):
        return box, asset, region, True
    control = _normalise_graphic_rect(control_raw, (0.0, 0.0, 0.0, 0.0))
    if _rect_overlap_area(box, control) <= 1e-9:
        return box, asset, region, True
    bx, by, bw, bh = box
    candidates = [
        (bx, 0.10 + 0.01, bw, bh),
        (bx, 0.10 + 0.80 - bh - 0.01, bw, bh),
        (0.06, by, bw, bh),
        (0.06 + 0.88 - bw, by, bw, bh),
    ]
    best = candidates[0]
    best_overlap = _rect_overlap_area(best, control)
    for candidate in candidates[1:]:
        overlap = _rect_overlap_area(candidate, control)
        if overlap < best_overlap - 1e-9:
            best, best_overlap = candidate, overlap
    return best, asset, region, best_overlap <= 1e-9


def _graphics_html_and_js(
    graphics: Sequence[Mapping[str, Any]],
    *,
    resolved_style: Mapping[str, Any],
    duration: float,
    hero_windows: Sequence[tuple[float, float]] = (),
    occupied_windows: Sequence[tuple[float, float]] = (),
) -> tuple[list[str], list[str], list[tuple[float, float]]]:
    """Render catalog graphic cues into ``#overlay-layer`` with word-anchored reveals.

    Cues come from ``meta.style_overrides.graphics`` (produced by
    ``backend.pipeline.graphic_direction``). Geometry (``box``), resolved reveal
    times and motion timings are code-owned; this function never invents them.
    """
    parts: list[str] = []
    js: list[str] = []
    windows: list[tuple[float, float]] = []
    colors = list((resolved_style.get("emphasis") or {}).get("colors") or ["#E7B84B"])
    items = sorted(
        [
            cue for cue in graphics
            if isinstance(cue, Mapping) and str(cue.get("spec_id") or "").strip()
        ],
        key=lambda cue: float(cue.get("t0", 0.0)),
    )
    for raw in items:
        try:
            t0 = max(0.0, float(raw.get("t0", 0.0)))
            t1 = min(float(duration), float(raw.get("t1", t0 + 1.0)))
        except (TypeError, ValueError):
            continue
        if t1 - t0 < 0.4:
            continue
        if any(t0 < h_end and h_start < t1 for h_start, h_end in hero_windows):
            continue
        if any(t0 < w_end + 0.12 and w_start - 0.12 < t1 for w_start, w_end in windows):
            continue
        if any(t0 < o_end + 0.10 and o_start - 0.10 < t1 for o_start, o_end in occupied_windows):
            continue
        box_raw = raw.get("box") if isinstance(raw.get("box"), Mapping) else {}
        try:
            bx = max(0.0, min(1.0, float(box_raw.get("x", 0.06))))
            by = max(0.0, min(1.0, float(box_raw.get("y", 0.10))))
            bw = max(0.05, min(1.0 - bx, float(box_raw.get("w", 0.88))))
            bh = max(0.04, min(1.0 - by, float(box_raw.get("h", 0.20))))
        except (TypeError, ValueError):
            continue
        spec_id = str(raw.get("spec_id") or "")
        slots = raw.get("slots") if isinstance(raw.get("slots"), Mapping) else {}
        reveals = raw.get("reveals") if isinstance(raw.get("reveals"), list) else []
        reveal_by_slot: dict[str, float] = {}
        for reveal in reveals:
            if not isinstance(reveal, Mapping) or reveal.get("slot") is None:
                continue
            try:
                reveal_t = float(reveal.get("t", t0))
            except (TypeError, ValueError):
                continue
            reveal_by_slot[str(reveal["slot"])] = max(t0, min(t1, reveal_t))
        motion = raw.get("motion") if isinstance(raw.get("motion"), Mapping) else {}
        try:
            in_s = max(0.08, min(1.2, float(motion.get("in_ms", 240) or 240) / 1000.0))
            out_s = max(0.06, min(0.6, float(motion.get("out_ms", 180) or 180) / 1000.0))
        except (TypeError, ValueError):
            in_s, out_s = 0.24, 0.18
        ease = str(motion.get("gsap_ease") or "power3.out")
        treatment_raw = raw.get("treatment") or motion.get("treatment") or "expressive"
        treatment = "quiet" if str(treatment_raw).strip().lower() == "quiet" else "expressive"
        quiet = treatment == "quiet"
        if quiet:
            in_s = min(in_s, 0.2)
            out_s = min(out_s, 0.16)
            ease = "power2.out"
        accent = str(colors[len(parts) % len(colors)] or "#E7B84B")

        idx = len(parts)
        gid = f"gfx-{idx}"
        body_id = f"{gid}-body"
        magnifier_asset = ""
        magnifier_region = (0.1, 0.1, 0.8, 0.8)
        magnifier_avoids = True
        if spec_id == "gfx_screen_magnifier":
            (bx, by, bw, bh), magnifier_asset, magnifier_region, magnifier_avoids = _magnifier_geometry(
                (bx, by, bw, bh), raw, slots
            )
        stage_style = (
            f"left:{round(bx * CANVAS_W)}px;top:{round(by * CANVAS_H)}px;"
            f"width:{round(bw * CANVAS_W)}px;height:{round(bh * CANVAS_H)}px;"
        )
        inner = ""
        if spec_id == "gfx_list_reveal":
            title = str(slots.get("title") or "").strip()
            if title:
                inner += f'<div class="hf-gfx-title">{_esc(title)}</div>'
            for i in range(1, 4):
                label = str(slots.get(f"item_{i}") or "").strip()
                if not label:
                    continue
                item_id = f"{gid}-item-{i}"
                inner += (
                    f'<div id="{item_id}" class="hf-gfx-item">'
                    f'<span class="hf-gfx-num">{i:02d}</span>'
                    f'<span>{_esc(label)}</span></div>'
                )
                reveal_t = reveal_by_slot.get(f"item_{i}", t0)
                js.append(
                    f"tl.fromTo('#{item_id}', {{opacity:0, x:-26}}, "
                    f"{{opacity:1, x:0, duration:{_num(in_s)}, ease:{json.dumps(ease)}, "
                    f"immediateRender:false}}, {_num(reveal_t)});"
                )
        elif spec_id == "gfx_kinetic_stat":
            value = str(slots.get("value") or "").strip()
            label = str(slots.get("label") or "").strip()
            inner += f'<div class="hf-gfx-stat-value">{_esc(value)}</div>'
            if label:
                inner += f'<div class="hf-gfx-stat-label">{_esc(label)}</div>'
        elif spec_id == "gfx_chapter_card":
            number = str(slots.get("number") or "").strip()
            title = str(slots.get("title") or "").strip()
            subtitle = str(slots.get("subtitle") or "").strip()
            if number:
                inner += f'<div class="hf-gfx-chapter-num">{_esc(number)}</div>'
            inner += f'<div class="hf-gfx-chapter-title">{_esc(title)}</div>'
            if subtitle:
                inner += f'<div class="hf-gfx-chapter-sub">{_esc(subtitle)}</div>'
        elif spec_id == "gfx_two_state_compare":
            title = str(slots.get("title") or "").strip()
            left_label = str(slots.get("left_label") or "").strip()
            left_value = str(slots.get("left_value") or "").strip()
            right_label = str(slots.get("right_label") or "").strip()
            right_value = str(slots.get("right_value") or "").strip()
            if not (left_label or left_value or right_label or right_value):
                continue
            if title:
                inner += f'<div class="hf-gfx-title">{_esc(title)}</div>'
            divider = "" if quiet else "→"
            inner += (
                '<div class="hf-gfx-compare-row">'
                f'<div id="{gid}-left" class="hf-gfx-compare-side">'
                f'<div class="hf-gfx-compare-label">{_esc(left_label)}</div>'
                f'<div class="hf-gfx-compare-value">{_esc(left_value)}</div></div>'
                f'<div id="{gid}-divider" class="hf-gfx-compare-divider">{divider}</div>'
                f'<div id="{gid}-right" class="hf-gfx-compare-side hf-gfx-compare-side-right">'
                f'<div class="hf-gfx-compare-label">{_esc(right_label)}</div>'
                f'<div class="hf-gfx-compare-value">{_esc(right_value)}</div></div>'
                '</div>'
            )
            stagger_s = 0.0 if quiet else max(0.0, min(0.24, float(motion.get("stagger_ms", 0) or 0) / 1000.0))
            left_reveal = reveal_by_slot.get("left_label", reveal_by_slot.get("left_value", t0))
            right_reveal = reveal_by_slot.get(
                "right_label",
                reveal_by_slot.get("right_value", max(t0, min(t1, t0 + stagger_s))),
            )
            left_dx = -8 if quiet else -26
            right_dx = 8 if quiet else 26
            js.append(
                f"tl.fromTo('#{gid}-left', {{opacity:0, x:{left_dx}}}, "
                f"{{opacity:1, x:0, duration:{_num(in_s)}, ease:{json.dumps(ease)}, "
                f"immediateRender:false}}, {_num(left_reveal)});"
            )
            js.append(
                f"tl.fromTo('#{gid}-right', {{opacity:0, x:{right_dx}}}, "
                f"{{opacity:1, x:0, duration:{_num(in_s)}, ease:{json.dumps(ease)}, "
                f"immediateRender:false}}, {_num(right_reveal)});"
            )
        elif spec_id == "gfx_path_steps":
            title = str(slots.get("title") or "").strip()
            if title:
                inner += f'<div class="hf-gfx-title">{_esc(title)}</div>'
            step_parts: list[str] = []
            for i in range(1, 5):
                label = str(slots.get(f"item_{i}") or "").strip()
                if not label:
                    continue
                item_id = f"{gid}-item-{i}"
                step_parts.append(
                    f'<div id="{item_id}" class="hf-gfx-step">'
                    f'<span class="hf-gfx-step-node">{i}</span>'
                    f'<span class="hf-gfx-step-label">{_esc(label)}</span></div>'
                )
                reveal_t = reveal_by_slot.get(f"item_{i}", t0)
                dx = 0 if quiet else -18
                dy = 6 if quiet else 18
                scale_from = 1 if quiet else 0.96
                js.append(
                    f"tl.fromTo('#{item_id}', {{opacity:0, x:{dx}, y:{dy}, scale:{scale_from}}}, "
                    f"{{opacity:1, x:0, y:0, scale:1, duration:{_num(in_s)}, ease:{json.dumps(ease)}, "
                    f"immediateRender:false}}, {_num(reveal_t)});"
                )
            if not step_parts:
                continue
            inner += f'<div class="hf-gfx-path">{"".join(step_parts)}</div>'
        elif spec_id == "gfx_screen_magnifier":
            label = str(slots.get("label") or "").strip()
            detail = str(slots.get("detail") or "").strip()
            if not (label or detail or magnifier_asset):
                continue
            rx, ry, rw, rh = magnifier_region
            img = ""
            if magnifier_asset:
                img = (
                    f'<img class="hf-gfx-magnifier-img" src="{_esc(magnifier_asset)}" alt="" '
                    f'style="width:{_num(100.0 / rw, 1)}%;height:{_num(100.0 / rh, 1)}%;'
                    f'left:{_num((-rx / rw) * 100.0, 1)}%;top:{_num((-ry / rh) * 100.0, 1)}%;" />'
                )
            inner += (
                '<div class="hf-gfx-magnifier">'
                f'<div id="{gid}-lens" class="hf-gfx-magnifier-lens" '
                f'data-avoids-control="{"true" if magnifier_avoids else "false"}">'
                f'{img}<div class="hf-gfx-magnifier-cross"></div>'
                '<span class="hf-gfx-magnifier-tag">ZOOM</span></div>'
                '<div class="hf-gfx-magnifier-copy">'
                '<div class="hf-gfx-magnifier-kicker">Detail</div>'
                f'<div class="hf-gfx-magnifier-label">{_esc(label)}</div>'
            )
            if detail:
                inner += f'<div class="hf-gfx-magnifier-detail">{_esc(detail)}</div>'
            inner += '</div></div>'
            scale_from = 1.02 if quiet else 1.12
            js.append(
                f"tl.fromTo('#{gid}-lens', {{opacity:0, scale:{scale_from}}}, "
                f"{{opacity:1, scale:1, duration:{_num(in_s)}, ease:{json.dumps(ease)}, "
                f"immediateRender:false}}, {_num(t0)});"
            )
        else:
            values = [str(value).strip() for value in slots.values() if str(value).strip()]
            if values:
                inner += f'<div class="hf-gfx-generic-title">{_esc(values[0])}</div>'
            for extra in values[1:3]:
                inner += f'<div class="hf-gfx-generic-sub">{_esc(extra)}</div>'
        if not inner:
            continue

        body_class = "hf-gfx-card hf-gfx-quiet" if quiet else "hf-gfx-card"
        parts.append(
            f'<div id="{gid}" class="clip hf-gfx-stage" data-spec="{_esc(spec_id)}" '
            f'data-start="{_num(t0)}" data-duration="{_num(max(0.05, t1 - t0))}" '
            f'data-treatment="{treatment}" style="{stage_style}">'
            f'<div id="{body_id}" class="{body_class}" style="border-left-color:{_esc(accent)};">'
            f'{inner}</div></div>'
        )
        js.append(f"tl.set('#{gid}', {{opacity:1}}, {_num(t0)});")
        if spec_id == "gfx_kinetic_stat":
            js.append(
                f"tl.fromTo('#{body_id}', {{opacity:0, scale:0.92}}, "
                f"{{opacity:1, scale:1, duration:{_num(in_s)}, ease:'back.out(1.6)', "
                f"immediateRender:false}}, {_num(t0)});"
            )
        elif spec_id == "gfx_list_reveal":
            js.append(
                f"tl.fromTo('#{body_id}', {{opacity:0, y:14}}, "
                f"{{opacity:1, y:0, duration:{_num(in_s)}, ease:{json.dumps(ease)}, "
                f"immediateRender:false}}, {_num(t0)});"
            )
        else:
            js.append(
                f"tl.fromTo('#{body_id}', {{opacity:0, y:12}}, "
                f"{{opacity:1, y:0, duration:{_num(in_s)}, ease:{json.dumps(ease)}, "
                f"immediateRender:false}}, {_num(t0)});"
            )
        js.append(
            f"tl.to('#{gid}', {{opacity:0, duration:{_num(out_s)}, ease:'power2.in'}}, "
            f"{_num(max(t0 + in_s, t1 - out_s))});"
        )
        js.append(f"tl.set('#{gid}', {{opacity:0}}, {_num(min(float(duration), t1 + 0.005))});")
        windows.append((t0, t1))
    return parts, js, windows


def _caption_html(
    index: int,
    caption: Mapping[str, Any],
    *,
    style: Mapping[str, Any],
    emphasis_color: str,
    max_end: float | None = None,
    caption_y_pct: float | None = None,
    pill_bg: bool = False,
) -> tuple[str, dict[str, Any]]:
    t0 = float(caption.get("t0", 0.0))
    t1 = float(caption.get("t1", t0 + 0.5))
    cap_dur = max(0.25, t1 - t0)
    if max_end is not None:
        cap_dur = min(cap_dur, max(0.12, float(max_end) - t0))
    words_raw = [w for w in _as_list(caption.get("words")) if isinstance(w, Mapping)]
    emphasis = [int(i) for i in _as_list(caption.get("emphasis")) if isinstance(i, (int, float))]
    if not words_raw:
        return "", {}
    text = " ".join(str(w.get("w") or "") for w in words_raw)
    if not text.strip():
        return "", {}
    uppercase = bool((style.get("font") or {}).get("uppercase", True))
    font_size = _fit_font_size(style, words_raw)
    zone = caption_safe_zone(style)
    if caption_y_pct is None:
        y_center = caption_center_y(style)
    else:
        y_center = int(round(CANVAS_H * float(caption_y_pct) / 100.0))
        y_center = max(zone.top, min(zone.bottom, y_center))
    max_width = int(CANVAS_W * float(((style.get("position") or {}).get("max_width_pct", 88)) / 100.0))
    # A consistent translucent plate is what makes captions feel designed
    # rather than pasted on. When relocated to avoid baked-in subtitles, use
    # an opaque dark pill backdrop so it remains crisp over any background.
    if pill_bg:
        band_style = (
            "background:rgba(7,9,13,.88);border:1px solid rgba(255,255,255,.16);"
            "border-radius:18px;padding:0.18em 0.48em;"
            "backdrop-filter:blur(12px) saturate(120%);"
            "box-shadow:0 16px 42px rgba(0,0,0,.52);"
        )
    elif style.get("caption_band", True):
        band_style = (
            "background:rgba(7,9,13,.62);border:1px solid rgba(255,255,255,.09);"
            "border-radius:16px;padding:0.14em 0.42em;"
            "backdrop-filter:blur(10px) saturate(120%);"
            "box-shadow:0 14px 40px rgba(0,0,0,.32);"
        )
    else:
        band_style = ""
    gid = f"cap-{index}"
    spans: list[str] = []
    word_meta: list[dict[str, Any]] = []
    for wi, word in enumerate(words_raw):
        wid = f"{gid}-w{wi}"
        label = str(word.get("w") or "")
        if uppercase:
            label = label.upper()
        hot = ' style="color:%s"' % _esc(emphasis_color) if wi in emphasis else ""
        if wi in emphasis and (style.get("emphasis") or {}).get("pill"):
            hot = f' style="color:#111318;background:{_esc(emphasis_color)};border-radius:10px;padding:0 .14em;text-shadow:none;"'
        spans.append(f'<span class="hf-cap-w" id="{wid}"{hot}>{_esc(label)}</span>')
        word_meta.append(
            {
                "id": wid,
                "start": round(float(word.get("t0", t0)), 3),
                "end": round(float(word.get("t1", t1)), 3),
                "text": label,
            }
        )
    html_out = (
        f'<div id="{gid}" class="clip hf-cap" data-start="{_num(t0)}" '
        f'data-duration="{_num(cap_dur)}" '
        f'style="top:{y_center}px; transform:translateY(-50%); left:{zone.left}px; right:{CANVAS_W - zone.right}px;">'
        f'<div id="{gid}-in" class="hf-cap-inner" '
        f'style="font-size:{font_size}px; max-width:{max_width}px;{band_style}'
        f'{" text-transform:uppercase;" if uppercase else ""}">'
        + "".join(spans)
        + "</div></div>"
    )
    meta = {
        "id": gid,
        "start": round(t0, 3),
        "duration": round(cap_dur, 3),
        "words": word_meta,
        "emphasis": emphasis,
        "anim": str(caption.get("anim") or (style.get("anim") or {}).get("in") or "pop"),
        "emphasis_color": emphasis_color,
    }
    return html_out, meta


def _crop_motion_js(seg_index: int, panel_meta: Mapping[str, Any], seg: Mapping[str, Any]) -> list[str]:
    if panel_meta.get("full"):
        return []
    frames = panel_meta.get("keyframes") or []
    if not frames:
        return []
    panel_w = float(panel_meta.get("w") or CANVAS_W)
    panel_h = float(panel_meta.get("h") or CANVAS_H)
    src_w = float(panel_meta.get("src_w") or CANVAS_W)
    src_h = float(panel_meta.get("src_h") or CANVAS_H)
    base = panel_meta.get("base") or frames[0]
    sel = "#" + str(panel_meta["id"])
    tx, ty, scale = _panel_transform(frames[0], base, panel_w, panel_h, src_w, src_h)
    out = [
        f"tl.set({json.dumps(sel)}, {{x:{_num(tx)}, y:{_num(ty)}, scale:{_num(scale)}}}, {_num(float(seg['t0']))});"
    ]
    for prev, nxt in zip(frames, frames[1:]):
        if float(nxt["t"]) <= float(prev["t"]):
            continue
        tx, ty, scale = _panel_transform(nxt, base, panel_w, panel_h, src_w, src_h)
        dur = max(0.05, float(nxt["t"]) - float(prev["t"]))
        out.append(
            f"tl.to({json.dumps(sel)}, {{x:{_num(tx)}, y:{_num(ty)}, scale:{_num(scale)}, "
            f"duration:{_num(dur)}, ease:'power1.inOut'}}, {_num(float(prev['t']))});"
        )
    return out


def _sfx_plan(
    edit: Mapping[str, Any],
    style: Mapping[str, Any],
    caption_meta: Sequence[Mapping[str, Any]],
    fx: Sequence[Mapping[str, Any]],
    hero_meta: Sequence[Mapping[str, Any]] = (),
) -> list[dict[str, Any]]:
    style_sfx = style.get("sfx") or {}
    auto = bool(style_sfx.get("auto_cues", True))
    cues: list[dict[str, Any]] = []

    def add(t: float, asset_id: str, lufs: float, source: str) -> None:
        asset_id = str(asset_id or "").strip()
        if not asset_id:
            return
        cues.append({"t": round(max(0.0, float(t)), 3), "id": asset_id, "lufs": float(lufs), "source": source})

    for cue in _as_list(edit.get("sfx")):
        if not isinstance(cue, Mapping):
            continue
        add(cue.get("t", 0.0), cue.get("id", ""), cue.get("lufs", style_sfx.get("hook_lufs", -16)), "explicit")

    if auto:
        for meta in caption_meta:
            asset = sfx_for_text_preset(meta.get("anim"))
            if asset:
                add(meta.get("start", 0.0), asset, style_sfx.get("pop_gain_db", -22), "caption")
        for effect in fx:
            asset = sfx_for_fx(effect.get("type"))
            if asset:
                add(effect.get("t", 0.0), asset, style_sfx.get("hook_lufs", -16), "fx")
        for hero in hero_meta:
            anim = str(hero.get("anim") or "slam_scale")
            asset = "impact_boom" if anim in {"slam_scale", "bounce_scale", "blur_scale"} else "whoosh_soft"
            add(hero.get("start", 0.0), asset, style_sfx.get("hook_lufs", -16), "hero")
        if style_sfx.get("whoosh_on_layout_change"):
            # One whoosh at each layout boundary after the first, if the map
            # already carries whoosh.
            for seg in _as_list(edit.get("layout_segments"))[1:]:
                if isinstance(seg, Mapping):
                    add(seg.get("t0", 0.0), "whoosh", style_sfx.get("hook_lufs", -16) - 4, "layout")

    cues.sort(key=lambda c: (c["t"], c["id"]))
    # Keep explicit cues; thin out auto cues so the mix never sounds cheap.
    max_per_sec = float(style_sfx.get("max_per_sec", 0.7) or 0)
    min_gap = 1.0 / max_per_sec if max_per_sec > 0 else 0.0
    kept: list[dict[str, Any]] = []
    for cue in cues:
        if any(abs(cue["t"] - other["t"]) < 0.05 and cue["id"] == other["id"] for other in kept):
            continue
        if cue["source"] != "explicit" and any(
            other["source"] == "explicit" and abs(cue["t"] - other["t"]) < 0.05 for other in kept
        ):
            continue
        if cue["source"] != "explicit" and min_gap > 0 and any(
            abs(cue["t"] - other["t"]) < min_gap for other in kept
        ):
            continue
        kept.append(cue)
    return kept


def _gain_for_lufs(lufs: float) -> float:
    return max(0.2, min(1.0, (float(lufs) + 28.0) / 15.0))


def _write_project_files(project_dir: Path, clip_id: str) -> None:
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "hyperframes.json").write_text(
        json.dumps(
            {
                "$schema": "https://hyperframes.heygen.com/schema/hyperframes.json",
                "registry": "https://raw.githubusercontent.com/heygen-com/hyperframes/main/registry",
                "paths": {"blocks": "compositions", "components": "compositions/components", "assets": "assets"},
                "media": {"autoProxy": False},
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (project_dir / "package.json").write_text(
        json.dumps(
            {
                "name": "relativ-edit",
                "private": True,
                "type": "module",
                "scripts": {"render": "npx --yes hyperframes@0.9.104 render"},
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (project_dir / "meta.json").write_text(json.dumps({"id": f"relativ-{clip_id}"}, indent=2) + "\n", encoding="utf-8")


def build_edit_project(
    edit: Mapping[str, Any],
    style: Mapping[str, Any] | str | None = None,
    video_path: str | Path | None = None,
    *,
    out_dir: str | Path | None = None,
    fps: int | None = None,
    duration_s: float | None = None,
    premium_enabled: bool = False,
) -> EditProjectResult:
    """Compile ``edit.json`` + a style into a renderable Hyperframes project."""
    errors: list[str] = []
    warnings: list[str] = []

    if not isinstance(edit, Mapping):
        return EditProjectResult(ok=False, errors=["edit.json must be a JSON object"])
    overrides = (edit.get("meta") or {}).get("style_overrides") or {}
    chosen_style = style or edit.get("style") or next((c.get("style") for c in edit.get("captions") or [] if c.get("style")), "hormozi")
    resolved_style = load_style(chosen_style, overrides)
    duration = _duration(edit, duration_s)
    if duration <= 0:
        return EditProjectResult(ok=False, errors=["edit.json has no positive duration"])
    resolved_fps = int(fps or edit.get("fps") or FPS_DEFAULT)
    clip_id = str(edit.get("clip_id") or "clip")

    src: Path | None = None
    source = edit.get("source") if isinstance(edit.get("source"), Mapping) else {}
    candidate = video_path or (source or {}).get("path")
    if candidate:
        src = Path(str(candidate)).expanduser()
        if not src.is_file():
            warnings.append(f"source video not found: {src}")
            src = None
    if src is not None:
        try:
            probed = media.duration_s(src)
            if abs(probed - duration) > 0.25:
                warnings.append(
                    f"source duration {probed:.2f}s differs from edit duration {duration:.2f}s"
                )
        except media.MediaError as exc:
            warnings.append(f"could not probe source: {exc}")

    segments, seg_warnings = _normalise_segments(edit, duration)
    warnings.extend(seg_warnings)
    stacked_layout = any(seg.get("type") in {"stack_2", "stack_n", "facecam_stack"} for seg in segments)
    layout_style = resolved_style.get("layout") or {}
    fade = float(layout_style.get("fade_dur", 0.28))

    project_dir = (
        Path(out_dir)
        if out_dir is not None
        else engine_config.settings().renders_dir / clip_id / f"edit_{edit_sha(edit)}"
    )
    _write_project_files(project_dir, clip_id)

    video_src: str | None = None
    src_w, src_h = CANVAS_W, CANVAS_H
    if src is not None:
        try:
            probed_w, probed_h = media.video_size(src)
            if probed_w > 0 and probed_h > 0:
                src_w, src_h = probed_w, probed_h
        except media.MediaError:
            pass
        video_src = copy_source_video(src, project_dir, name=CLIP_NAME)
        try:
            has_audio = media.has_audio(src)
        except media.MediaError:
            has_audio = False
        audio_html = ""
        if has_audio:
            audio_html = (
                f'<audio id="a-roll" class="clip audio-carrier" src="{_esc(video_src)}" '
                f'data-start="0" data-duration="{_num(duration)}" data-has-audio="true"></audio>'
            )
    else:
        audio_html = ""

    layout_parts: list[str] = []
    panel_meta: list[list[dict[str, Any]]] = []
    for index, seg in enumerate(segments):
        part, panels = _layout_segment_html(
            index, seg, duration=duration, video_src=video_src, style=resolved_style, fade=fade,
            extend=index < len(segments) - 1, src_w=src_w, src_h=src_h,
        )
        layout_parts.append(part)
        panel_meta.append(panels)

    caption_parts: list[str] = []
    caption_meta: list[dict[str, Any]] = []
    colors = list((resolved_style.get("emphasis") or {}).get("colors") or ["#FFE600"])
    clean_captions = _deoverlap_captions(_as_list(edit.get("captions")), duration)
    for index, caption in enumerate(clean_captions):
        color = colors[index % len(colors)] if colors else "#FFE600"
        next_t0 = float(clean_captions[index + 1]["t0"]) - _CAP_MIN_GAP_S if index + 1 < len(clean_captions) else duration
        caption_t0 = float(caption.get("t0", 0.0))
        active_seg = next((seg for seg in segments if seg["t0"] <= caption_t0 < seg["t1"]), None)
        explicit_y_pct = caption.get("y_pct")
        scene = (active_seg or {}).get("scene") or {}
        if explicit_y_pct is None and scene.get("crop") and scene.get("height_frac"):
            divider = float(scene["height_frac"])
            explicit_y_pct = 50 if scene.get("host_strip") else 100 * (1 - divider if scene.get("position") == "bottom" else divider)
        caption_y_pct = (
            float(explicit_y_pct)
            if explicit_y_pct is not None
            else 100 / 3 if active_seg and _balanced_rows(active_seg, src_w, src_h)
            else (50.0 if active_seg and active_seg.get("type") in {"stack_2", "stack_n", "facecam_stack"} else None)
        )
        part, meta = _caption_html(
            index, caption, style=resolved_style, emphasis_color=color,
            max_end=next_t0, caption_y_pct=caption_y_pct,
            pill_bg=bool(caption.get("pill_bg")),
        )
        if part:
            caption_parts.append(part)
            caption_meta.append(meta)

    # Text-behind sandwich: layout video (already above), giant word, then a
    # range-local VP9-alpha cutout. A hero without a matching accepted matte is
    # intentionally omitted; ordinary captions remain untouched.
    hero_style = resolved_style.get("text_behind") or {}
    hero_font = hero_style.get("font") or {}
    hero_colors = list(hero_style.get("fill") or colors or ["#FFE600"])
    matte_ranges = [item for item in _as_list(edit.get("matte_ranges")) if isinstance(item, Mapping)]
    hero_parts: list[str] = []
    cutout_parts: list[str] = []
    hero_meta: list[dict[str, Any]] = []
    fallback_fx: list[dict[str, Any]] = []
    for index, raw in enumerate(_as_list(edit.get("hero_text")) if hero_style.get("enabled", True) else []):
        if not isinstance(raw, Mapping):
            continue
        t0 = float(raw.get("t0", 0.0))
        t1 = float(raw.get("t1", t0))
        matching = next(
            (
                item for item in matte_ranges
                if item.get("enabled", True)
                and abs(float(item.get("t0", -99.0)) - t0) <= 1.0 / max(1, resolved_fps) + 1e-6
                and (item.get("qc") or {}).get("accepted")
            ),
            None,
        )
        cutout_source = Path(str((matching or {}).get("cutout_path") or "")).expanduser()
        if not raw.get("enabled", True) or float(raw.get("occlusion", 0) or 0) > min(.4, float(hero_style.get("max_occlusion", .4))) or matching is None or not cutout_source.is_file():
            if hero_style.get("fallback") == "foreground_punch":
                fallback_fx.append({"t": t0, "dur": min(.3, t1-t0), "type": "punch_zoom", "intensity": .35, "seed": 0})
            warnings.append(f"hero_text[{index}]: no QC-approved cutout; normal captions retained")
            continue
        duration_hero = max(0.1, t1 - t0)
        asset_rel = Path("assets") / "mattes" / f"cutout_{index}.webm"
        asset_dst = project_dir / asset_rel
        asset_dst.parent.mkdir(parents=True, exist_ok=True)
        if not asset_dst.exists() or asset_dst.stat().st_size != cutout_source.stat().st_size:
            shutil.copy2(cutout_source, asset_dst)
        word = str(raw.get("word") or "").strip()
        if bool(hero_font.get("uppercase", True)):
            word = word.upper()
        x_pct = float(raw.get("x_pct", 50.0))
        y_pct = float(raw.get("y_pct", 35.0))
        width_pct = float(raw.get("width_pct", 90.0))
        configured_size = int(hero_font.get("size") or 360)
        # Deterministic font-metric guard: keep the complete word inside its
        # authored width. Browser font fitting would add an async layout pass.
        font_size = min(
            configured_size,
            int(CANVAS_W * width_pct / 100.0 / max(1.0, len(word) * 0.68)),
        )
        color_idx = int(raw.get("color_idx", 0))
        color = hero_colors[color_idx % len(hero_colors)] if hero_colors else "#FFE600"
        hid = f"hero-{index}"
        left_pct = max(0.0, x_pct - width_pct / 2.0)
        outline_width = float(hero_style.get("outline_width", 0) or 0)
        hero_parts.append(
            f'<div id="{hid}" class="clip hero-word" data-start="{_num(t0)}" data-duration="{_num(duration_hero)}">'
            f'<div id="{hid}-in" class="hero-word-in" style="left:{_num(left_pct)}%;top:{_num(y_pct)}%;width:{_num(width_pct)}%;">'
            f'<span id="{hid}-text" class="hero-word-text" style="font-family:{_esc(hero_font.get("family", (resolved_style.get("font") or {}).get("family", "Montserrat")))};'
            f'font-weight:{int(hero_font.get("weight", 800))};font-size:{font_size}px;color:{_esc(color)};'
            f'-webkit-text-stroke:{_num(outline_width)}px {_esc(hero_style.get("outline", "#000000"))};'
            f'paint-order:stroke fill;text-shadow:{_esc(hero_style.get("glow", "none"))};">{_esc(word)}</span></div></div>'
        )
        cutout_parts.append(
            f'<video id="{hid}-cutout" class="clip hero-cutout" src="{_esc(asset_rel.as_posix())}" '
            f'data-start="{_num(t0)}" data-duration="{_num(duration_hero)}" muted playsinline data-layout-allow-occlusion></video>'
        )
        hero_meta.append(
            {
                "id": hid,
                "start": t0,
                "duration": duration_hero,
                "anim": str(raw.get("anim") or hero_style.get("entrance") or "slam_scale"),
            }
        )

    fx = [f for f in _as_list(edit.get("fx")) if isinstance(f, Mapping)]
    if "zoom" in overrides or "cadence" in overrides:
        # Format Copy can change cadence on an already-generated edit document.
        fx = [f for f in fx if f.get("type") != "punch_zoom"]
        fx.extend({"t": t, "dur": .3, "type": "punch_zoom", "intensity": .35, "seed": 0}
                  for t in punch_times(duration, resolved_style, clip_id))
    fx.extend(fallback_fx)
    hero_windows = [
        (float(meta["start"]) - 0.15, float(meta["start"]) + float(meta["duration"]) + 0.15)
        for meta in hero_meta
    ]
    from .premium_effects import CSS as premium_css, REGISTRY, compile_effects

    premium = compile_effects(edit, project_dir, duration, resolved_fps, premium_enabled)
    warnings.extend(premium["warnings"])
    opening = premium["plan"]["opening"]["type"]
    opening_end = REGISTRY["opening"][opening]["duration"] if opening != "none" else 0
    # Heavy camera moves never overlap: keep the earliest, skip the rest.
    heavy = {"shake", "punch_zoom", "slow_push", "motion_blur"}
    accepted_fx: list[dict[str, Any]] = []
    for effect in fx:
        kind = str(effect.get("type") or "")
        if kind not in heavy:
            warnings.append(f"fx: unknown type '{kind}' skipped")
            continue
        start = float(effect.get("t", 0.0))
        dur = max(0.08, float(effect.get("dur", 0.3)))
        if start < opening_end:
            continue
        if kind == "punch_zoom" and any(start < h_end and h_start < start + dur for h_start, h_end in hero_windows):
            continue
        clash = next(
            (
                other
                for other in accepted_fx
                if start < float(other["t"]) + float(other.get("dur", 0.3))
                and float(other["t"]) < start + dur
            ),
            None,
        )
        if clash:
            warnings.append(
                f"fx: '{kind}' at {start:.2f}s overlaps '{clash.get('type')}' at {clash.get('t'):.2f}s; skipped"
            )
            continue
        accepted_fx.append({**effect, "t": start, "dur": dur})

    font = font_file(resolved_style)
    font_src = ""
    if font is not None:
        rel = Path("assets") / "fonts" / font.name
        dst = project_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if not dst.exists() or dst.stat().st_size != font.stat().st_size:
            shutil.copy2(font, dst)
        font_src = rel.as_posix()
    else:
        warnings.append("style font file not found; falling back to system sans-serif")

    sfx_plan = _sfx_plan(edit, resolved_style, caption_meta, accepted_fx, hero_meta)
    library = AssetLibrary.load()
    sfx_html: list[str] = []
    installed_sfx: list[dict[str, Any]] = []
    for index, cue in enumerate(sfx_plan):
        asset_id = str(cue["id"])
        if asset_id not in library_by_id(library):
            mapped = {"whoosh": "whoosh_soft", "hit": "impact_boom", "pop": "pop_tick"}.get(asset_id)
            if mapped:
                asset_id = mapped
        try:
            rel = library.install(asset_id, "sfx", project_dir)
        except (KeyError, FileNotFoundError) as exc:
            warnings.append(f"sfx: {cue['id']} not installed ({exc})")
            continue
        gain = _gain_for_lufs(cue.get("lufs", -16))
        sfx_html.append(
            f'<audio id="sfx-{index}" class="clip" src="{_esc(rel)}" '
            f'data-start="{_num(cue["t"])}" data-duration="0.6" data-volume="{_num(gain)}"></audio>'
        )
        installed_sfx.append({**cue, "asset_id": asset_id, "gain": round(gain, 3)})

    # --- timeline ---------------------------------------------------------
    js: list[str] = []
    js.append("gsap.set('#layout-0', { opacity: 1 });")
    for index, seg in enumerate(segments):
        if index == 0:
            continue
        js.append(f"gsap.set('#layout-{index}', {{ opacity: 0 }});")
        t0 = float(seg["t0"])
        if str(style_transition(resolved_style)) == "slide":
            js.append(
                f"tl.fromTo('#layout-{index}', {{ opacity: 0, y: 42 }}, "
                f"{{ opacity: 1, y: 0, duration: {_num(fade)}, ease: 'power2.out', immediateRender: false }}, {_num(t0)});"
            )
            js.append(
                f"tl.to('#layout-{index - 1}', {{ opacity: 0, y: -30, duration: {_num(fade)}, ease: 'power2.in' }}, {_num(t0)});"
            )
        else:
            js.append(
                f"tl.fromTo('#layout-{index}', {{ opacity: 0 }}, "
                f"{{ opacity: 1, duration: {_num(fade)}, ease: 'power2.out', immediateRender: false }}, {_num(t0)});"
            )
            js.append(
                f"tl.to('#layout-{index - 1}', {{ opacity: 0, duration: {_num(fade)}, ease: 'power2.in' }}, {_num(t0)});"
            )
    for index, seg in enumerate(segments):
        for panel in panel_meta[index]:
            js.extend(_crop_motion_js(index, panel, seg))

    hero_in_dur = float(hero_style.get("in_dur", 0.32) or 0.32)
    hero_exit_dur = float(hero_style.get("exit_dur", 0.16) or 0.16)
    hero_parallax = float(hero_style.get("parallax_px", 0) or 0)
    raw_cam_scale = hero_style.get("camera_scale")
    camera_scale = float(raw_cam_scale) if raw_cam_scale is not None else (1.022 if hero_parallax else 1.0)
    for meta in hero_meta:
        preset = resolve_hero_preset(str(meta["anim"]))
        start = float(meta["start"])
        span = float(meta["duration"])
        incoming = min(hero_in_dur if meta["anim"] == "slam_scale" else preset.in_dur, max(0.1, span * 0.45))
        outgoing = min(hero_exit_dur if meta["anim"] == "slam_scale" else preset.out_dur, max(0.08, span * 0.25))
        target = f"#{meta['id']}-in"
        text_target = f"#{meta['id']}-text"
        cutout_target = f"#{meta['id']}-cutout"
        from_state = dict(preset.enter)
        exit_state = {**dict(preset.exit), "duration": round(outgoing, 3), "ease": "power3.in"}
        js.append(
            f"tl.fromTo({json.dumps(target)}, {json.dumps(from_state, sort_keys=True)}, "
            f"{{opacity:1,scale:1,x:0,y:0,filter:'blur(0px)',duration:{_num(incoming)},ease:{json.dumps(preset.ease)},immediateRender:false}}, {_num(start)});"
        )
        if resolved_style.get("name") == "p2":
            seg_idx = next((i for i, segment in enumerate(segments) if float(segment["t0"]) <= start < float(segment["t1"])), 0)
            focus_target = json.dumps(f"#layout-{seg_idx}")
            focus = f"blur({float(hero_style.get('focus_blur_px', 3))}px) brightness({float(hero_style.get('focus_dim', .72))})"
            js.append(f"tl.fromTo({focus_target}, {{filter:'blur(0px) brightness(1)'}}, {{filter:{json.dumps(focus)},duration:{_num(incoming)},ease:'power3.out',immediateRender:false}}, {_num(start)});")
            js.append(f"tl.to({focus_target}, {{filter:'blur(0px) brightness(1)',duration:{_num(outgoing)},ease:'power2.in'}}, {_num(start+span-outgoing)});")
        if hero_parallax:
            js.append(
                f"tl.fromTo({json.dumps(text_target)}, {{x:{_num(hero_parallax)}}}, "
                f"{{x:{_num(-hero_parallax)},duration:{_num(span)},ease:'none',immediateRender:false}}, {_num(start)});"
            )
        if abs(camera_scale - 1.0) > 1e-3 and span >= 0.4:
            fx_clashes = any(
                start < float(f["t"]) + float(f.get("dur", 0.3)) and float(f["t"]) < start + span
                for f in accepted_fx
            )
            seg_idx = next(
                (i for i, s in enumerate(segments) if float(s["t0"]) <= start < float(s["t1"])),
                0,
            )
            if not fx_clashes:
                push_dur = max(0.2, span - outgoing)
                if camera_scale < 1.0:
                    # Zoom out the entire locked stage (footage + hero layer + subject cutout)
                    # while keeping #cap-layer outside #stage crisp and anchored.
                    zoom_in = min(0.32, push_dur * 0.55)
                    js.append(f"tl.set('#stage', {{transformOrigin:'50% 44%'}}, {_num(start)});")
                    js.append(
                        f"tl.fromTo('#stage', {{scale:1, borderRadius:'0px', boxShadow:'0 0 0 rgba(0,0,0,0)'}}, "
                        f"{{scale:{_num(camera_scale)}, borderRadius:'28px', boxShadow:'0 24px 64px rgba(0,0,0,0.65)', "
                        f"duration:{_num(zoom_in)}, ease:'power3.out', immediateRender:false}}, {_num(start)});"
                    )
                    js.append(
                        f"tl.to('#stage', {{scale:1, borderRadius:'0px', boxShadow:'0 0 0 rgba(0,0,0,0)', "
                        f"duration:{_num(outgoing)}, ease:'power2.inOut'}}, {_num(start + push_dur)});"
                    )
                else:
                    for layer_sel in (f"#layout-{seg_idx}", cutout_target):
                        js.append(
                            f"tl.set({json.dumps(layer_sel)}, {{transformOrigin:'50% 42%'}}, {_num(start)});"
                        )
                        js.append(
                            f"tl.fromTo({json.dumps(layer_sel)}, {{scale:1}}, "
                            f"{{scale:{_num(camera_scale)},duration:{_num(push_dur)},ease:'power1.out',immediateRender:false}}, {_num(start)});"
                        )
                        js.append(
                            f"tl.to({json.dumps(layer_sel)}, {{scale:1,duration:{_num(outgoing)},ease:'power1.inOut'}}, {_num(start + push_dur)});"
                        )
        js.append(
            f"tl.to({json.dumps(target)}, {json.dumps(exit_state, sort_keys=True)}, {_num(max(start + incoming, start + span - outgoing))});"
        )

    # Director-planned hook/callout overlays plus optional V2 scene text nodes.
    raw_overlays: list[Mapping[str, Any]] = [
        o for o in (_as_list(edit.get("overlays")) + _as_list(overrides.get("director_overlays")))
        if isinstance(o, Mapping)
    ]
    if stacked_layout:
        raw_overlays = []
    for node in _iter_scene_nodes(edit.get("scene")):
        nkind = str(node.get("kind") or "")
        if nkind == "text" and str(node.get("text") or "").strip():
            if stacked_layout:
                continue
            tr = node.get("transform") if isinstance(node.get("transform"), Mapping) else {}
            y_frac = float(tr.get("y", 0.14))
            raw_overlays.append(
                {
                    "text": str(node.get("text")),
                    "t0": float(node.get("t0", 0.0)),
                    "t1": float(node.get("t1", duration)),
                    "y_pct": max(11.0, min(48.0, y_frac * 100.0 if y_frac <= 1.0 else y_frac)),
                    "kind": "hook_title" if float(node.get("t0", 0.0)) <= 1.0 else "beat_callout",
                }
            )
        elif nkind in {"video", "image"} and node.get("src"):
            nsrc = Path(str(node["src"])).expanduser()
            if not nsrc.is_absolute() and not nsrc.is_file():
                warnings.append(f"scene[{node.get('id', '?')}]: asset not found: {node['src']}")

    raw_graphics = (
        []
        if stacked_layout
        else [g for g in _as_list(overrides.get("graphics")) if isinstance(g, Mapping)]
    )
    graphic_parts, graphic_js, graphic_windows = _graphics_html_and_js(
        raw_graphics,
        resolved_style=resolved_style,
        duration=duration,
        hero_windows=hero_windows,
    )
    if graphic_windows:
        raw_overlays = [
            o for o in raw_overlays
            if not any(
                float(o.get("t0", 0.0)) < w_end + 0.12
                and w_start - 0.12 < float(o.get("t1", duration))
                for w_start, w_end in graphic_windows
            )
        ]
    overlay_parts, overlay_js, overlay_windows = _overlay_html_and_js(
        raw_overlays,
        resolved_style=resolved_style,
        duration=duration,
        hero_windows=hero_windows,
        occupied_windows=graphic_windows,
    )
    js.extend(graphic_js)
    js.extend(overlay_js)
    overlay_parts = [*graphic_parts, *overlay_parts]

    from blocks.editorial import editorial_callouts
    blocked_windows = list(hero_windows) + list(overlay_windows)
    callout_captions = [
        c for c in clean_captions
        if not any(float(c["t0"]) < w1 and w0 < float(c["t1"]) for w0, w1 in blocked_windows)
    ]
    if stacked_layout:
        callout_html, callout_js = "", []
    else:
        callout_html, callout_js = editorial_callouts(callout_captions, resolved_style, duration)
    caption_parts.append(callout_html)
    js.extend(callout_js)

    for meta in caption_meta:
        payload = {
            **({key: value for key, value in (resolved_style.get("anim") or {}).items() if key in {"in_dur", "out_dur", "ease"}} if resolved_style.get("name") in {"p1", "p2", "p3"} or "anim" in overrides else {}),
            "base_color": (resolved_style.get("text") or {}).get("fill", "#FFFFFF"),
            "pill": bool((resolved_style.get("emphasis") or {}).get("pill")),
            "anim": meta["anim"],
            "highlight_color": meta["emphasis_color"],
            "emphasis": meta["emphasis"],
        }
        call_meta = {
            "start": meta["start"],
            "duration": meta["duration"],
            "groups": [
                {
                    "id": meta["id"],
                    "start": meta["start"],
                    "duration": meta["duration"],
                    "words": meta["words"],
                    "emphasis": meta["emphasis"],
                }
            ],
            "emphasis": meta["emphasis"],
        }
        js.append(
            f"HF_BLOCKS['caption_style'](tl, {json.dumps(meta['id'])}, "
            f"{json.dumps(payload, sort_keys=True)}, {json.dumps(call_meta, sort_keys=True)});"
        )

    for index, effect in enumerate(accepted_fx):
        kind = str(effect.get("type"))
        preset = resolve_fx_preset(kind)
        params = {k: v for k, v in preset.items() if k not in ("block", "sfx")}
        params["scale"] = float(effect.get("scale") or (resolved_style.get("zoom") or {}).get("punch_scale", preset.get("scale", 1.08)))
        if kind == "punch_zoom":
            params["dur"] = float((resolved_style.get("zoom") or {}).get("dur", .2))
            params["easing"] = (resolved_style.get("zoom") or {}).get("ease", "power3.out")
        params["seed"] = int(effect.get("seed") or preset.get("seed", 1) or 1)
        if "intensity" in effect:
            params["intensity"] = float(effect["intensity"])
        params["motion_blur"] = float(effect.get("motion_blur") or preset.get("motion_blur", 0) or 0)
        block = str(preset.get("block") or ("shake" if kind == "shake" else "zoom"))
        target = "#stage"
        meta_js = {"start": round(float(effect["t"]), 3), "duration": round(float(effect["dur"]), 3), "source": target}
        js.append(
            f"HF_BLOCKS[{json.dumps(block)}](tl, {json.dumps('fx-' + str(index) + '-' + kind)}, "
            f"{json.dumps(params, sort_keys=True)}, {json.dumps(meta_js, sort_keys=True)});"
        )

    anim_js = "\n".join(
        [
            blocks.load_anim("caption_style"),
            blocks.load_anim("shake"),
            blocks.load_anim("zoom"),
            blocks.load_anim("sfx"),
        ]
    )

    lay = resolved_style.get("layout") or {}
    css = Template(_LAYOUT_CSS).substitute(
        WIDTH=CANVAS_W,
        HEIGHT=CANVAS_H,
        FONT_FAMILY=_esc((resolved_style.get("font") or {}).get("family", "Montserrat")),
        FONT_WEIGHT=int((resolved_style.get("font") or {}).get("weight", 800)),
        LINE_HEIGHT=float((resolved_style.get("font") or {}).get("line_height", 1.05)),
        LETTER_SPACING=str((resolved_style.get("font") or {}).get("letter_spacing", "-0.01em")),
        CAP_MAX_WIDTH=int(CANVAS_W * float(((resolved_style.get("position") or {}).get("max_width_pct", 88)) / 100)),
        TEXT_FILL=str((resolved_style.get("text") or {}).get("fill", "#FFFFFF")),
        STROKE_WIDTH=int((resolved_style.get("text") or {}).get("stroke_width", 10)),
        STROKE_COLOR=str((resolved_style.get("text") or {}).get("stroke", "#000000")),
        TEXT_SHADOW=str((resolved_style.get("text") or {}).get("shadow", "none")),
        BLUR_SIGMA=float(lay.get("blur_sigma", 28)),
        BLUR_DIM=float(lay.get("blur_dim", 0.55)),
        SUBJECT_SHADOW=str(hero_style.get("subject_shadow", "0 18px 36px rgba(0,0,0,.30)")),
    )

    grade = resolved_style.get("grade") or {}
    def grade_value(key: str) -> float:
        try:
            value = float(grade.get(key, 1))
            return max(0., min(4., value)) if math.isfinite(value) else 1.
        except (TypeError, ValueError):
            return 1.
    css += "\n:root {" + ";".join(f"--grade-{key}:{grade_value(key):.4f}" for key in ("brightness", "contrast", "saturate")) + ";}\n"
    css += ".panel-video {filter:brightness(var(--grade-brightness)) contrast(var(--grade-contrast)) saturate(var(--grade-saturate));}\n"
    css += ".hero-cutout {filter:brightness(var(--grade-brightness)) contrast(var(--grade-contrast)) saturate(var(--grade-saturate)) drop-shadow(" + str(hero_style.get("subject_shadow", "0 18px 36px rgba(0,0,0,.30)")) + ");}\n"
    gsap = _gsap_rel(project_dir)
    if premium["html"]:
        css += premium_css
        anim_js += "\n" + premium["scripts"]
        js.extend(premium["js"])
    index_html = _INDEX.substitute(
        CAMERA_OPEN='<div id="premium-camera">' if opening_end else "",
        CAMERA_CLOSE="</div>" if opening_end else "",
        PREMIUM_HTML=('<div id="premium-effects">' + premium["html"] + "</div>") if premium["html"] else "",
        WIDTH=CANVAS_W,
        HEIGHT=CANVAS_H,
        CLIP_ID=_esc(clip_id),
        FONT_FAMILY=_esc((resolved_style.get("font") or {}).get("family", "Montserrat")),
        FONT_SRC=font_src or "assets/fonts/Montserrat-ExtraBold.ttf",
        FONT_WEIGHT=int((resolved_style.get("font") or {}).get("weight", 800)),
        LAYOUT_CSS=css,
        DURATION=_num(duration),
        FPS=resolved_fps,
        LAYOUT_HTML="\n".join(layout_parts),
        HERO_HTML="\n".join(hero_parts),
        CUTOUT_HTML="\n".join(cutout_parts),
        OVERLAY_HTML="\n".join(overlay_parts),
        CAPTION_HTML="\n".join(caption_parts),
        AUDIO_HTML="\n".join([audio_html, *sfx_html]),
        GSAP_SRC=gsap,
        ANIM_JS=_indent(anim_js, 4),
        TIMELINE_JS=_indent("\n".join(js), 4),
    )
    html_path = project_dir / "index.html"
    html_path.write_text(index_html, encoding="utf-8")

    (project_dir / "render.config.json").write_text(
        json.dumps(
            {
                "clip_id": clip_id,
                "edit_sha256": edit_sha(edit),
                "style": resolved_style.get("name", "custom"),
                "duration_s": round(duration, 3),
                "fps": resolved_fps,
                "layout_segments": len(segments),
                "caption_groups": len(caption_meta),
                "fx": [{"type": f.get("type"), "t": f.get("t"), "dur": f.get("dur")} for f in accepted_fx],
                "sfx": installed_sfx,
                "warnings": warnings,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )

    return EditProjectResult(
        ok=True,
        errors=errors,
        warnings=warnings,
        project_dir=str(project_dir),
        html_path=str(html_path),
        duration_s=duration,
        fps=resolved_fps,
        style_name=str(resolved_style.get("name", "custom")),
        layout_segments=len(segments),
        caption_groups=len(caption_meta),
        fx_count=len(accepted_fx),
        sfx_count=len(installed_sfx),
    )


def style_transition(style: Mapping[str, Any]) -> str:
    return str(((style.get("layout") or {}).get("transition") or "crossfade")).lower()


def library_by_id(library: AssetLibrary) -> set[str]:
    return {asset.id for asset in library}


def _gsap_rel(project_dir: Path) -> str:
    rel = Path("assets") / "vendor" / "gsap.min.js"
    dst = project_dir / rel
    for candidate in (
        engine_config.REPO_ROOT / "hyperframes" / "node_modules" / "gsap" / "dist" / "gsap.min.js",
        engine_config.REPO_ROOT / "blocks" / "_sandbox" / "node_modules" / "gsap" / "dist" / "gsap.min.js",
    ):
        if candidate.is_file():
            dst.parent.mkdir(parents=True, exist_ok=True)
            if not dst.exists() or dst.stat().st_size != candidate.stat().st_size:
                shutil.copy2(candidate, dst)
            return rel.as_posix()
    return "https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js"


def _indent(text: str, spaces: int) -> str:
    pad = " " * spaces
    return "\n".join(pad + line if line.strip() else line for line in text.splitlines())
