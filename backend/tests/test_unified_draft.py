"""Offline tests for 480p draft rendering & localized single-beat FFmpeg pickup splicing.

Exercises real tiny FFmpeg renders (zero external network/LLM calls):
  - Layer 1 (Draft): dimension math, full 480p render across primitives via actual
    unified renderer, layout parity (SSIM) vs downscaled canonical render, video-only
    input, contact sheet, sidecar metadata.
  - Layer 2 (Segment Reuse): closed-GOP keyframe-aligned stream-copy pickup
    (`pickup_gop_copy`), non-closed-GOP frame-exact filter splice (`pickup_filter_splice`),
    transition-bleed updates, localized caption & asset replacement, exact cache hit,
    audio sync & delayed-audio handling, `polish_audio=True` pickup & fallback.
  - Safety & Fallbacks: every cache/source/profile/font/topology/timing/ratio fallback,
    locked-version/overwrite refusal, locked-scene refusal, version/hash mismatch,
    trusted-source & symlink-escape rejection, temp cleanup on failure.
  - Router API (`backend.routers.unified_draft`): owner isolation, stale hash 409,
    draft non-approval guarantee, pickup draft reuse, export approval gate.
"""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
import numpy as np
from PIL import Image, ImageDraw
import pytest

from backend.pipeline.unified_edit import (
    SceneLockedError,
    timeline_from_dict,
    timeline_to_dict,
)
from backend.pipeline.unified_edit.compositor import render_unified_timeline
from backend.pipeline.unified_edit.draft import (
    LockedArtifactError,
    UntrustedSourceError,
    VersionMismatchError,
    compute_dirty_frame_window,
    compute_draft_dimensions,
    count_video_frames,
    file_sha256,
    list_keyframe_indices,
    load_render_metadata,
    metadata_path_for,
    record_external_render_metadata,
    render_draft_timeline,
    render_with_segment_reuse,
    validate_trusted_source,
)
from backend.pipeline.unified_edit.parity import _ssim_luma
from backend.routers import auth_router, unified_draft, unified_edit_router

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")
HAS_FFMPEG = bool(FFMPEG and FFPROBE)


# ---------------------------------------------------------------------------
# Helpers (tiny synthetic offline media & assets)
# ---------------------------------------------------------------------------


def _make_assets(workdir: Path) -> None:
    etch = Image.new("RGB", (320, 480), (255, 255, 255))
    d = ImageDraw.Draw(etch)
    d.rectangle((50, 40, 270, 200), outline=(20, 20, 20), width=8)
    d.ellipse((90, 260, 230, 400), outline=(20, 20, 20), width=8)
    etch.save(workdir / "etch.png")

    etch2 = Image.new("RGB", (320, 480), (255, 255, 255))
    d2 = ImageDraw.Draw(etch2)
    d2.polygon([(160, 40), (280, 200), (40, 200)], outline=(15, 15, 15), width=8)
    etch2.save(workdir / "etch2.png")

    arr = np.zeros((320, 480, 3), dtype=np.uint8)
    arr[:, :, 0] = np.linspace(30, 190, 480, dtype=np.uint8)
    arr[:, :, 1] = np.linspace(45, 130, 320, dtype=np.uint8)[:, None]
    arr[:, :, 2] = 95
    Image.fromarray(arr, mode="RGB").save(workdir / "photo.jpg")


def _make_source_video(
    path: Path,
    *,
    width: int = 360,
    height: int = 640,
    fps: int = 10,
    duration: float = 6.0,
    with_audio: bool = True,
    freq_hz: int = 440,
    audio_delay_ms: int = 0,
    color: str = "#1E3A5F",
) -> Path:
    cmd = [
        FFMPEG, "-nostdin", "-v", "error", "-y",
        "-f", "lavfi", "-i", f"color=c={color}:s={width}x{height}:r={fps}:d={duration}",
    ]
    if with_audio:
        cmd.extend(["-f", "lavfi", "-i", f"sine=frequency={freq_hz}:sample_rate=48000:duration={duration}"])
        if audio_delay_ms > 0:
            cmd.extend([
                "-af", f"adelay={audio_delay_ms}|{audio_delay_ms},atrim=0:{duration}",
            ])
        cmd.extend(["-c:a", "aac", "-b:a", "128k"])
    cmd.extend([
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart", str(path),
    ])
    subprocess.run(cmd, check=True, timeout=30)
    return path


def _timeline_dict(
    *,
    width: int = 1080,
    height: int = 1920,
    fps: int = 10,
    duration: float = 6.0,
    s1_hero: str = "First",
    s2_hero: str = "Before",
    s2_surface: str = "paper",
    s2_transition: str = "crossfade",
    s3_transition: str = "crossfade",
    s1_asset: Optional[str] = None,
    s2_asset: Optional[str] = None,
    s3_asset: Optional[str] = None,
    transition_sec: float = 0.2,
) -> dict:
    s1_params: dict = {"motion": "push_in", "zoom_amount": 0.05}
    if s1_asset:
        s1_params = {"surface": "primary", "asset_id": s1_asset, "kicker": "ONE", "hero": s1_hero}
        s1_prim = "editorial_cutout"
    else:
        s1_prim = "speaker_camera"

    s2_params: dict = {
        "surface": s2_surface,
        "kicker": "BEAT TWO",
        "hero": s2_hero,
        "hero_size": 148,
        "transition_in": s2_transition,
    }
    s2_prim = "kinetic_typo"
    if s2_asset:
        s2_prim = "editorial_cutout"
        s2_params = {
            "surface": s2_surface,
            "asset_id": s2_asset,
            "kicker": "BEAT TWO",
            "hero": s2_hero,
            "transition_in": s2_transition,
        }

    s3_params: dict = {"motion": "none", "transition_in": s3_transition}
    s3_prim = "speaker_camera"
    if s3_asset:
        s3_prim = "full_bleed_broll"
        s3_params = {
            "asset_id": s3_asset,
            "grade": "moody",
            "motion": "ken_burns_in",
            "kicker": "THREE",
            "hero": "Close",
            "transition_in": s3_transition,
        }

    return {
        "version": "1.0",
        "title": "Draft Pickup Test",
        "width": width,
        "height": height,
        "fps": fps,
        "duration": duration,
        "art_direction": {
            "preset": "minimal_editorial",
            "pacing": {"transition_sec": transition_sec},
        },
        "assets": {
            "etch": {
                "path": "etch.png",
                "kind": "etching",
                "cutout_mode": "edge_flood_etching",
                "provider": "local",
                "license": "owned",
            },
            "etch2": {
                "path": "etch2.png",
                "kind": "etching",
                "cutout_mode": "edge_flood_etching",
                "provider": "local",
                "license": "owned",
            },
            "photo": {
                "path": "photo.jpg",
                "kind": "photo",
                "cutout_mode": "none",
                "provider": "local",
                "license": "owned",
            },
        },
        "captions": [
            {"start": 0.1, "end": 1.8, "lead": "Hook line", "hero": s1_hero},
            {"start": 4.2, "end": 5.8, "lead": "Closing", "hero": "thought."},
        ],
        "camera_tracks": [
            {"start": 0.0, "end": duration, "crop_x": 0.5, "motion": "none", "caption_y": 0.70}
        ],
        "scenes": [
            {"id": "s1", "primitive": s1_prim, "start": 0.0, "end": 2.0, "params": s1_params},
            {"id": "s2", "primitive": s2_prim, "start": 2.0, "end": 4.0, "params": s2_params},
            {"id": "s3", "primitive": s3_prim, "start": 4.0, "end": 6.0, "params": s3_params},
        ],
    }


def _decode_frame_gray(video_path: Path, frame_idx: int, *, size: tuple[int, int] = (120, 214)) -> np.ndarray:
    w, h = size
    raw = subprocess.check_output(
        [
            FFMPEG, "-nostdin", "-v", "error",
            "-i", str(video_path),
            "-vf", f"select=eq(n\\,{frame_idx}),scale={w}:{h}",
            "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "pipe:1",
        ],
        timeout=20,
    )
    return np.frombuffer(raw, dtype=np.uint8).reshape((h, w)).astype(np.float64)


def _dominant_hz(video_path: Path, *, at_sec: float = 0.5, dur_sec: float = 1.0) -> float:
    pcm = subprocess.check_output(
        [
            FFMPEG, "-nostdin", "-v", "error",
            "-ss", f"{at_sec:.2f}", "-t", f"{dur_sec:.2f}",
            "-i", str(video_path),
            "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "pipe:1",
        ],
        timeout=20,
    )
    samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
    spec = np.abs(np.fft.rfft(samples))
    freqs = np.fft.rfftfreq(len(samples), d=1.0 / 16000.0)
    spec[0] = 0.0
    return float(freqs[int(np.argmax(spec))])


def _make_api_client(user_box: dict) -> TestClient:
    app = FastAPI()
    app.include_router(unified_edit_router.router)
    app.include_router(unified_draft.router)

    async def _fake_user():
        return user_box["user"]

    app.dependency_overrides[auth_router.get_current_user] = _fake_user
    return TestClient(app)


# ---------------------------------------------------------------------------
# Layer 1: Draft Dimension Math & 480p Draft Render Tests
# ---------------------------------------------------------------------------


def test_compute_draft_dimensions_aspect_even_and_no_upscale():
    assert compute_draft_dimensions(1080, 1920) == (480, 854)
    assert compute_draft_dimensions(1920, 1080) == (854, 480)
    assert compute_draft_dimensions(1080, 1080) == (480, 480)
    assert compute_draft_dimensions(360, 640) == (360, 640)
    assert compute_draft_dimensions(359, 641) == (358, 640)
    with pytest.raises(ValueError):
        compute_draft_dimensions(0, 1920)
    with pytest.raises(ValueError):
        compute_draft_dimensions(1080, 1920, short_side=0)


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg/ffprobe unavailable")
def test_draft_480p_layout_parity_and_metadata(tmp_path: Path):
    _make_assets(tmp_path)
    src = _make_source_video(tmp_path / "src.mp4", width=360, height=640, fps=10, duration=6.0)
    tl = timeline_from_dict(_timeline_dict(s1_asset="etch", s3_asset="photo"))

    draft_out = tmp_path / "draft_v1.mp4"
    sheet = tmp_path / "draft_sheet.jpg"
    res = render_draft_timeline(
        tl,
        src,
        draft_out,
        short_side=480,
        version_id="v1",
        asset_base_dir=tmp_path,
        contact_sheet_path=sheet,
        gop_frames=10,
        threads=2,
    )
    assert res.ok
    assert res.strategy == "full_draft"
    assert (res.width, res.height) == (480, 854)
    assert res.frames_written == 60
    assert res.frames_rendered == 60
    assert res.frames_reused == 0
    assert res.probe.has_audio is True
    assert res.av_sync_delta_ms < 50.0
    assert sheet.is_file() and sheet.stat().st_size > 1000
    assert count_video_frames(draft_out) == 60
    assert list_keyframe_indices(draft_out, 10) == [0, 10, 20, 30, 40, 50]

    meta = load_render_metadata(draft_out)
    assert meta is not None
    assert meta["version_id"] == "v1"
    assert meta["profile"]["closed_gop"] is True
    assert meta["output_sha256"] == file_sha256(draft_out)
    assert meta["source_sha256"] == file_sha256(src)
    assert "etch" in meta["asset_fingerprints"] and "photo" in meta["asset_fingerprints"]
    assert res.font_manifest

    # Compare layout parity against actual unmodified render_unified_timeline (downscaled!)
    full_out = tmp_path / "full_v1.mp4"
    full_res = render_unified_timeline(tl, src, full_out, asset_base_dir=tmp_path, crf=20, preset="ultrafast", threads=2)
    assert full_res.ok
    for idx in (5, 25, 45):
        a = _decode_frame_gray(full_out, idx, size=(120, 214))
        b = _decode_frame_gray(draft_out, idx, size=(120, 214))
        assert _ssim_luma(a, b) >= 0.94, f"Layout parity SSIM low at frame {idx}"


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg/ffprobe unavailable")
def test_draft_video_only_input(tmp_path: Path):
    _make_assets(tmp_path)
    src = _make_source_video(tmp_path / "silent.mp4", with_audio=False, fps=10, duration=3.0)
    tl = timeline_from_dict(_timeline_dict(width=360, height=640, fps=10, duration=3.0) | {
        "scenes": [
            {"id": "s1", "primitive": "speaker_camera", "start": 0.0, "end": 1.5, "params": {"motion": "none"}},
            {"id": "s2", "primitive": "kinetic_typo", "start": 1.5, "end": 3.0, "params": {"surface": "paper", "hero": "Silent"}},
        ],
        "captions": [],
        "camera_tracks": [{"start": 0.0, "end": 3.0, "motion": "none", "caption_y": 0.70}],
    })
    out = tmp_path / "draft_silent.mp4"
    res = render_draft_timeline(tl, src, out, asset_base_dir=tmp_path, threads=2)
    assert res.ok
    assert res.probe.has_audio is False
    assert count_video_frames(out) == 30


# ---------------------------------------------------------------------------
# Layer 2: Localized Single-Beat Pickup Splicing (GOP copy & Filter Splice)
# ---------------------------------------------------------------------------


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg/ffprobe unavailable")
def test_single_beat_gop_copy_pickup_matches_full_render_and_audio(tmp_path: Path):
    _make_assets(tmp_path)
    src = _make_source_video(tmp_path / "src.mp4", fps=10, duration=6.0, freq_hz=520)

    tl_v1 = timeline_from_dict(_timeline_dict(width=360, height=640, fps=10, duration=6.0, s2_hero="Before", s2_surface="paper"))
    tl_v2 = timeline_from_dict(_timeline_dict(width=360, height=640, fps=10, duration=6.0, s2_hero="After!", s2_surface="dark"))

    v1_path = tmp_path / "draft_v1.mp4"
    r1 = render_draft_timeline(
        tl_v1, src, v1_path, version_id="v1", asset_base_dir=tmp_path, gop_frames=10, threads=2
    )
    assert r1.ok
    v1_sha_before = file_sha256(v1_path)

    # Pickup render for v2 reusing v1
    v2_pickup = tmp_path / "draft_v2_pickup.mp4"
    r2 = render_with_segment_reuse(
        tl_v2,
        src,
        v2_pickup,
        base_video_path=v1_path,
        mode="draft",
        version_id="v2",
        asset_base_dir=tmp_path,
        gop_frames=10,
        threads=2,
        contact_sheet_path=tmp_path / "v2_sheet.jpg",
    )
    assert r2.ok
    assert r2.strategy == "pickup_gop_copy"
    assert r2.fallback_reason is None
    assert r2.dirty_scene_id == "s2"
    assert r2.frames_reused > 0
    assert r2.frames_rendered < r2.frames_written
    assert r2.frames_written == 60
    assert count_video_frames(v2_pickup) == 60
    assert r2.av_sync_delta_ms < 50.0
    # v1 artifact must remain completely untouched
    assert file_sha256(v1_path) == v1_sha_before
    # Audio frequency preserved across splice points
    for at in (0.5, 2.5, 4.5):
        assert abs(_dominant_hz(v2_pickup, at_sec=at, dur_sec=0.8) - 520.0) < 12.0

    # Compare EVERY region against a fresh full render of v2 (prefix, edited beat, transition bleed into s3, suffix)
    v2_full = tmp_path / "draft_v2_full.mp4"
    rf = render_draft_timeline(
        tl_v2, src, v2_full, version_id="v2_full", asset_base_dir=tmp_path, gop_frames=10, threads=2
    )
    assert rf.ok
    for idx in (0, 5, 19, 20, 25, 39, 40, 41, 42, 50, 59):
        a = _decode_frame_gray(v2_full, idx, size=(120, 214))
        b = _decode_frame_gray(v2_pickup, idx, size=(120, 214))
        assert _ssim_luma(a, b) >= 0.96, f"Pickup vs full mismatch at frame {idx}"

    # Verify edited beat actually changed relative to v1!
    v1_mid = _decode_frame_gray(v1_path, 28, size=(120, 214))
    v2_mid = _decode_frame_gray(v2_pickup, 28, size=(120, 214))
    assert _ssim_luma(v1_mid, v2_mid) < 0.70


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg/ffprobe unavailable")
def test_transition_bleed_into_next_scene_and_delayed_audio(tmp_path: Path):
    _make_assets(tmp_path)
    src = _make_source_video(tmp_path / "delayed.mp4", fps=10, duration=6.0, freq_hz=440, audio_delay_ms=120)

    # s1 changes from dark speaker_camera to paper editorial_cutout; s2 has dip_dark transition_in!
    tl_v1 = timeline_from_dict(_timeline_dict(width=360, height=640, fps=10, duration=6.0, s2_transition="dip_dark"))
    d2 = _timeline_dict(width=360, height=640, fps=10, duration=6.0, s1_asset="etch", s1_hero="Changed!", s2_transition="dip_dark")
    tl_v2 = timeline_from_dict(d2)

    s0, e0, total = compute_dirty_frame_window(tl_v2, tl_v2.scenes[0])
    assert s0 == 0 and e0 >= 23 and total == 60  # must include dip_dark bleed past frame 20!

    v1_path = tmp_path / "d1.mp4"
    render_draft_timeline(tl_v1, src, v1_path, version_id="v1", asset_base_dir=tmp_path, gop_frames=10, threads=2)

    v2_pickup = tmp_path / "d2_pickup.mp4"
    r2 = render_with_segment_reuse(
        tl_v2, src, v2_pickup, base_video_path=v1_path, version_id="v2",
        asset_base_dir=tmp_path, gop_frames=10, threads=2,
    )
    assert r2.ok and r2.strategy == "pickup_gop_copy"
    assert r2.av_sync_delta_ms < 50.0

    v2_full = tmp_path / "d2_full.mp4"
    render_draft_timeline(tl_v2, src, v2_full, version_id="v2f", asset_base_dir=tmp_path, gop_frames=10, threads=2)
    for idx in (20, 21, 22, 23, 35, 55):
        assert _ssim_luma(_decode_frame_gray(v2_full, idx), _decode_frame_gray(v2_pickup, idx)) >= 0.96


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg/ffprobe unavailable")
def test_non_closed_gop_base_uses_filter_complex_exact_splice(tmp_path: Path):
    _make_assets(tmp_path)
    src = _make_source_video(tmp_path / "src.mp4", fps=10, duration=6.0)
    tl_v1 = timeline_from_dict(_timeline_dict(width=360, height=640, fps=10, duration=6.0, s2_hero="Old"))
    tl_v2 = timeline_from_dict(_timeline_dict(width=360, height=640, fps=10, duration=6.0, s2_hero="New!", s2_surface="dark"))

    # Render base via unmodified render_unified_timeline (NOT closed-GOP!)
    base = tmp_path / "base_export.mp4"
    comp = render_unified_timeline(tl_v1, src, base, asset_base_dir=tmp_path, crf=17, preset="veryfast", threads=2)
    assert comp.ok
    record_external_render_metadata(
        base,
        tl_v1,
        src,
        version_id="v1",
        asset_base_dir=tmp_path,
        font_manifest=comp.font_manifest,
        mode="export",
        crf=17,
        preset="veryfast",
        closed_gop=False,
    )

    out = tmp_path / "v2_export.mp4"
    res = render_with_segment_reuse(
        tl_v2,
        src,
        out,
        base_video_path=base,
        mode="export",
        version_id="v2",
        asset_base_dir=tmp_path,
        closed_gop=False,
        crf=17,
        preset="veryfast",
        threads=2,
    )
    assert res.ok
    assert res.strategy == "pickup_filter_splice"
    assert res.frames_reused > 0
    assert res.frames_rendered < 60
    assert count_video_frames(out) == 60
    assert res.av_sync_delta_ms < 50.0


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg/ffprobe unavailable")
def test_polish_audio_pickup_and_exact_cache_hit(tmp_path: Path):
    _make_assets(tmp_path)
    src = _make_source_video(tmp_path / "src.mp4", fps=10, duration=6.0, freq_hz=440)
    tl_v1 = timeline_from_dict(_timeline_dict(width=360, height=640, fps=10, duration=6.0, s2_hero="One"))
    tl_v2 = timeline_from_dict(_timeline_dict(width=360, height=640, fps=10, duration=6.0, s2_hero="Two", s2_surface="dark"))

    v1 = tmp_path / "v1_pol.mp4"
    r1 = render_draft_timeline(tl_v1, src, v1, version_id="v1", asset_base_dir=tmp_path, polish_audio=True, gop_frames=10, threads=2)
    assert r1.ok and r1.probe.has_audio

    # Exact cache hit on identical timeline -> zero FFmpeg re-render
    v1_copy = tmp_path / "v1_copy.mp4"
    rh = render_with_segment_reuse(
        tl_v1, src, v1_copy, base_video_path=v1, version_id="v1",
        asset_base_dir=tmp_path, polish_audio=True, gop_frames=10, threads=2,
    )
    assert rh.ok and rh.strategy == "cache_hit" and rh.frames_rendered == 0 and rh.frames_reused == 60

    # Pickup with polish_audio=True re-applies dialogue/SFX cleanly over untouched source audio
    v2 = tmp_path / "v2_pol.mp4"
    r2 = render_with_segment_reuse(
        tl_v2, src, v2, base_video_path=v1, version_id="v2",
        asset_base_dir=tmp_path, polish_audio=True, gop_frames=10, threads=2,
    )
    assert r2.ok and r2.strategy == "pickup_gop_copy"
    assert count_video_frames(v2) == 60
    assert r2.av_sync_delta_ms < 50.0


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg/ffprobe unavailable")
def test_asset_sha_invalidation_single_vs_shared_and_caption_locality(tmp_path: Path):
    _make_assets(tmp_path)
    src = _make_source_video(tmp_path / "src.mp4", fps=10, duration=6.0)
    # Single-scene asset overwrite triggers single-beat pickup
    tl_single = timeline_from_dict(_timeline_dict(width=360, height=640, fps=10, duration=6.0, s2_asset="etch"))
    v1 = tmp_path / "single_v1.mp4"
    render_draft_timeline(tl_single, src, v1, version_id="v1", asset_base_dir=tmp_path, gop_frames=10, threads=2)

    # Overwrite etch.png in place at the exact same path!
    shutil.copy2(tmp_path / "etch2.png", tmp_path / "etch.png")
    v2 = tmp_path / "single_v2.mp4"
    r2 = render_with_segment_reuse(
        tl_single, src, v2, base_video_path=v1, version_id="v2",
        asset_base_dir=tmp_path, gop_frames=10, threads=2,
    )
    assert r2.ok and r2.strategy == "pickup_gop_copy" and r2.dirty_scene_id == "s2"

    # Shared asset overwrite (referenced by BOTH s1 and s2) triggers full fallback!
    tl_shared = timeline_from_dict(_timeline_dict(width=360, height=640, fps=10, duration=6.0, s1_asset="etch", s2_asset="etch"))
    vs1 = tmp_path / "shared_v1.mp4"
    render_draft_timeline(tl_shared, src, vs1, version_id="v1", asset_base_dir=tmp_path, gop_frames=10, threads=2)
    # Change etch.png again
    img = Image.new("RGB", (320, 480), (255, 255, 255))
    ImageDraw.Draw(img).rectangle((20, 20, 300, 460), outline=(10, 10, 10), width=14)
    img.save(tmp_path / "etch.png")
    vs2 = tmp_path / "shared_v2.mp4"
    rs2 = render_with_segment_reuse(
        tl_shared, src, vs2, base_video_path=vs1, version_id="v2",
        asset_base_dir=tmp_path, gop_frames=10, threads=2,
    )
    assert rs2.ok and rs2.strategy == "full_fallback" and rs2.fallback_reason == "shared_asset_changed"

    # Caption change localized to s1 stays pickup; multi-scene caption change falls back!
    base_d = _timeline_dict(width=360, height=640, fps=10, duration=6.0)
    tl_c0 = timeline_from_dict(base_d)
    vc0 = tmp_path / "cap_v1.mp4"
    render_draft_timeline(tl_c0, src, vc0, version_id="v1", asset_base_dir=tmp_path, gop_frames=10, threads=2)

    local_cap_d = deepcopy(base_d)
    local_cap_d["captions"][0]["hero"] = "Updated"
    rc_local = render_with_segment_reuse(
        timeline_from_dict(local_cap_d), src, tmp_path / "cap_v2.mp4", base_video_path=vc0,
        version_id="v2", asset_base_dir=tmp_path, gop_frames=10, threads=2,
    )
    assert rc_local.ok and rc_local.strategy == "pickup_gop_copy" and rc_local.dirty_scene_id == "s1"

    multi_cap_d = deepcopy(base_d)
    multi_cap_d["captions"][0]["hero"] = "Updated"
    multi_cap_d["captions"][1]["hero"] = "AlsoUpdated"
    rc_multi = render_with_segment_reuse(
        timeline_from_dict(multi_cap_d), src, tmp_path / "cap_v3.mp4", base_video_path=vc0,
        version_id="v3", asset_base_dir=tmp_path, gop_frames=10, threads=2,
    )
    assert rc_multi.ok and rc_multi.strategy == "full_fallback" and rc_multi.fallback_reason == "captions_changed_multi_scene"


# ---------------------------------------------------------------------------
# Safety, Fallback Guards, Locked-Version & Trusted-Source Tests
# ---------------------------------------------------------------------------


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg/ffprobe unavailable")
def test_all_fallback_reasons_and_splice_failure_recovery(tmp_path: Path):
    _make_assets(tmp_path)
    src = _make_source_video(tmp_path / "src.mp4", fps=10, duration=6.0)
    src2 = _make_source_video(tmp_path / "src2.mp4", fps=10, duration=6.0, color="#5F1E1E")
    base_d = _timeline_dict(width=360, height=640, fps=10, duration=6.0)
    tl_v1 = timeline_from_dict(base_d)
    v1 = tmp_path / "v1.mp4"
    render_draft_timeline(tl_v1, src, v1, version_id="v1", asset_base_dir=tmp_path, gop_frames=10, threads=2)

    # 1. Missing base
    r = render_with_segment_reuse(tl_v1, src, tmp_path / "f1.mp4", base_video_path=tmp_path / "nope.mp4", asset_base_dir=tmp_path, gop_frames=10, threads=2)
    assert r.strategy == "full_fallback" and r.fallback_reason == "missing_base_render"

    # 2. Missing sidecar metadata
    no_meta = tmp_path / "no_meta.mp4"
    shutil.copy2(v1, no_meta)
    r = render_with_segment_reuse(tl_v1, src, tmp_path / "f2.mp4", base_video_path=no_meta, asset_base_dir=tmp_path, gop_frames=10, threads=2)
    assert r.strategy == "full_fallback" and r.fallback_reason == "missing_base_metadata"

    # 3. Tampered base video bytes (output_sha256 mismatch)
    tampered = tmp_path / "tampered.mp4"
    shutil.copy2(v1, tampered)
    shutil.copy2(metadata_path_for(v1), metadata_path_for(tampered))
    data = bytearray(tampered.read_bytes())
    data[-10] ^= 0xFF
    tampered.write_bytes(data)
    r = render_with_segment_reuse(tl_v1, src, tmp_path / "f3.mp4", base_video_path=tampered, asset_base_dir=tmp_path, gop_frames=10, threads=2)
    assert r.strategy == "full_fallback" and r.fallback_reason == "base_output_hash_mismatch"

    # 4. Changed source_map_hash
    r = render_with_segment_reuse(tl_v1, src, tmp_path / "f4.mp4", base_video_path=v1, source_map_hash="different123", asset_base_dir=tmp_path, gop_frames=10, threads=2)
    assert r.strategy == "full_fallback" and r.fallback_reason == "source_map_mismatch"

    # 5. Changed source file on disk
    r = render_with_segment_reuse(tl_v1, src2, tmp_path / "f5.mp4", base_video_path=v1, asset_base_dir=tmp_path, gop_frames=10, threads=2)
    assert r.strategy == "full_fallback" and r.fallback_reason == "source_file_changed"

    # 6. Profile mismatch (different CRF)
    r = render_with_segment_reuse(tl_v1, src, tmp_path / "f6.mp4", base_video_path=v1, crf=24, asset_base_dir=tmp_path, gop_frames=10, threads=2)
    assert r.strategy == "full_fallback" and r.fallback_reason == "profile_mismatch"

    # 7. Font manifest mismatch
    meta_font = deepcopy(load_render_metadata(v1))
    meta_font["font_manifest"] = {"Inter-Bold": {"filename": "other.ttf", "sha256_12": "000000000000"}}
    fbad = tmp_path / "fontbad.mp4"
    shutil.copy2(v1, fbad)
    metadata_path_for(fbad).write_text(json.dumps(meta_font), encoding="utf-8")
    r = render_with_segment_reuse(tl_v1, src, tmp_path / "f7.mp4", base_video_path=fbad, asset_base_dir=tmp_path, gop_frames=10, threads=2)
    assert r.strategy == "full_fallback" and r.fallback_reason == "font_manifest_mismatch"

    # 8. Art direction / camera tracks / topology / timing / multiple scenes / dirty ratio
    art_d = deepcopy(base_d)
    art_d["art_direction"]["preset"] = "warm_documentary"
    assert render_with_segment_reuse(timeline_from_dict(art_d), src, tmp_path / "f8.mp4", base_video_path=v1, asset_base_dir=tmp_path, gop_frames=10, threads=2).fallback_reason == "art_direction_changed"

    cam_d = deepcopy(base_d)
    cam_d["camera_tracks"][0]["motion"] = "push_in"
    assert render_with_segment_reuse(timeline_from_dict(cam_d), src, tmp_path / "f9.mp4", base_video_path=v1, asset_base_dir=tmp_path, gop_frames=10, threads=2).fallback_reason == "camera_tracks_changed"

    topo_d = deepcopy(base_d)
    topo_d["scenes"][0]["id"] = "s1_renamed"
    assert render_with_segment_reuse(timeline_from_dict(topo_d), src, tmp_path / "f10.mp4", base_video_path=v1, asset_base_dir=tmp_path, gop_frames=10, threads=2).fallback_reason == "scene_topology_changed"

    time_d = deepcopy(base_d)
    time_d["scenes"][0]["end"] = 2.5
    time_d["scenes"][1]["start"] = 2.5
    assert render_with_segment_reuse(timeline_from_dict(time_d), src, tmp_path / "f11.mp4", base_video_path=v1, asset_base_dir=tmp_path, gop_frames=10, threads=2).fallback_reason == "scene_timing_changed"

    two_d = deepcopy(base_d)
    two_d["scenes"][0]["params"]["motion"] = "pull_out"
    two_d["scenes"][1]["params"]["hero"] = "Two"
    assert render_with_segment_reuse(timeline_from_dict(two_d), src, tmp_path / "f12.mp4", base_video_path=v1, asset_base_dir=tmp_path, gop_frames=10, threads=2).fallback_reason == "multiple_scenes_changed"

    one_d = deepcopy(base_d)
    one_d["scenes"][1]["params"]["hero"] = "Ratio"
    r_ratio = render_with_segment_reuse(timeline_from_dict(one_d), src, tmp_path / "f13.mp4", base_video_path=v1, max_dirty_ratio=0.10, asset_base_dir=tmp_path, gop_frames=10, threads=2)
    assert r_ratio.strategy == "full_fallback" and r_ratio.fallback_reason == "dirty_span_too_large"

    # 9. Runtime splice exception cleanly recovers via full fallback
    with patch("backend.pipeline.unified_edit.draft.splice_single_beat_pickup", side_effect=RuntimeError("boom")):
        r_rec = render_with_segment_reuse(timeline_from_dict(one_d), src, tmp_path / "f14.mp4", base_video_path=v1, asset_base_dir=tmp_path, gop_frames=10, threads=2)
        assert r_rec.ok and r_rec.strategy == "full_fallback"
        assert r_rec.fallback_reason == "pickup_splice_failed:RuntimeError"


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg/ffprobe unavailable")
def test_locked_version_locked_scene_and_trusted_source_guards(tmp_path: Path):
    _make_assets(tmp_path)
    trusted = tmp_path / "trusted"
    outside = tmp_path / "outside"
    trusted.mkdir()
    outside.mkdir()
    src = _make_source_video(trusted / "src.mp4", fps=10, duration=4.0)
    evil = _make_source_video(outside / "evil.mp4", fps=10, duration=4.0)
    escape_link = trusted / "link.mp4"
    escape_link.symlink_to(evil)

    # Trusted source guards
    with pytest.raises(UntrustedSourceError):
        validate_trusted_source("https://example.com/video.mp4")
    with pytest.raises(UntrustedSourceError):
        validate_trusted_source(evil, allowed_roots=[trusted])
    with pytest.raises(UntrustedSourceError):
        validate_trusted_source(escape_link, allowed_roots=[trusted])
    with pytest.raises(UntrustedSourceError):
        validate_trusted_source(src, allowed_roots=[trusted], expected_sha256="deadbeef" * 8)
    assert validate_trusted_source(src, allowed_roots=[trusted], expected_sha256=file_sha256(src)) == src.resolve()

    tl_v1 = timeline_from_dict(_timeline_dict(width=360, height=640, fps=10, duration=4.0) | {
        "scenes": [
            {"id": "s1", "primitive": "speaker_camera", "start": 0.0, "end": 2.0, "params": {"motion": "none"}},
            {"id": "s2", "primitive": "kinetic_typo", "start": 2.0, "end": 4.0, "params": {"surface": "paper", "hero": "Lock"}},
        ],
        "captions": [],
        "camera_tracks": [{"start": 0.0, "end": 4.0, "motion": "none", "caption_y": 0.70}],
    })
    tl_v2_d = timeline_to_dict(tl_v1)
    tl_v2_d["scenes"][1]["params"]["hero"] = "Changed"
    tl_v2 = timeline_from_dict(tl_v2_d)

    # Untrusted asset root rejected
    tl_asset = timeline_from_dict(_timeline_dict(width=360, height=640, fps=10, duration=4.0, s1_asset="etch") | {
        "scenes": [{"id": "s1", "primitive": "editorial_cutout", "start": 0.0, "end": 4.0, "params": {"surface": "primary", "asset_id": "etch", "hero": "Hi"}}],
        "captions": [],
        "camera_tracks": [{"start": 0.0, "end": 4.0, "motion": "none", "caption_y": 0.70}],
    })
    with pytest.raises(UntrustedSourceError):
        render_draft_timeline(tl_asset, src, tmp_path / "bad_asset.mp4", asset_base_dir=tmp_path, allowed_asset_roots=[trusted])

    # Version / hash mismatch rejected
    with pytest.raises(VersionMismatchError):
        render_draft_timeline(tl_v1, src, tmp_path / "vm.mp4", version_id="v1", expected_version_id="v9", asset_base_dir=tmp_path)
    with pytest.raises(VersionMismatchError):
        render_draft_timeline(tl_v1, src, tmp_path / "hm.mp4", timeline_hash="aaa111", expected_timeline_hash="bbb222", asset_base_dir=tmp_path)

    # Locked artifact cannot be overwritten in place or by another version
    locked_v1 = tmp_path / "locked_v1.mp4"
    r1 = render_draft_timeline(tl_v1, src, locked_v1, version_id="v1", locked_version=True, asset_base_dir=tmp_path, gop_frames=10, threads=2)
    assert r1.locked_version is True
    with pytest.raises(LockedArtifactError):
        render_with_segment_reuse(tl_v2, src, locked_v1, base_video_path=locked_v1, version_id="v2", asset_base_dir=tmp_path)
    with pytest.raises(LockedArtifactError):
        render_draft_timeline(tl_v2, src, locked_v1, version_id="v2", asset_base_dir=tmp_path)

    # Locked scene mutation rejected
    with pytest.raises(SceneLockedError):
        render_with_segment_reuse(
            tl_v2, src, tmp_path / "out_v2.mp4", base_video_path=locked_v1,
            version_id="v2", locked_scene_ids=["s2"], asset_base_dir=tmp_path, gop_frames=10, threads=2,
        )

    # Failed render leaves no temp files or poisoning sidecar
    bad_out = tmp_path / "failed.mp4"
    with patch("backend.pipeline.unified_edit.draft._render_frame_range_to_video", side_effect=RuntimeError("render_boom")):
        with pytest.raises(RuntimeError, match="render_boom"):
            render_draft_timeline(tl_v1, src, bad_out, asset_base_dir=tmp_path)
    assert not bad_out.exists()
    assert not metadata_path_for(bad_out).exists()
    assert list(tmp_path.glob(".failed.*")) == []


# ---------------------------------------------------------------------------
# Router API Integration Tests (`backend.routers.unified_draft`)
# ---------------------------------------------------------------------------


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg/ffprobe unavailable")
def test_unified_draft_router_isolation_pickup_and_approval_gates(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("UNIFIED_EDIT_STORE_DIR", str(tmp_path / "store"))
    monkeypatch.setattr(unified_edit_router, "TEMP_DIR", tmp_path)

    user_a = SimpleNamespace(id="draftUserA1", email="siddharthc050505@gmail.com", is_admin=True)
    user_b = SimpleNamespace(id="draftUserB2", email="deeprajsharma592@gmail.com", is_admin=False)
    box = {"user": user_a}
    client = _make_api_client(box)

    # Upload a tiny real video through the real media endpoint (owner-isolated)
    raw_mp4 = _make_source_video(tmp_path / "upload.mp4", width=360, height=640, fps=10, duration=6.0, freq_hz=440)
    up_resp = client.post(
        "/api/v1/edit/unified/media",
        files=[("files", ("take.mp4", raw_mp4.read_bytes(), "video/mp4"))],
    )
    assert up_resp.status_code == 201, up_resp.text
    mid = up_resp.json()["media"][0]["media_id"]

    # Create a session with an injected planner returning a 3-scene 6.0s timeline
    tl_dict = _timeline_dict(width=360, height=640, fps=10, duration=6.0, s2_hero="DraftOne")
    monkeypatch.setattr(unified_edit_router, "_TEST_PLANNER_FN", lambda _p: json.dumps(tl_dict))
    monkeypatch.setattr(unified_edit_router, "_TEST_VLM_FN", None)
    sess_resp = client.post(
        "/api/v1/edit/unified/sessions",
        json={
            "title": "Draft API Test",
            "media_ids": [mid],
            "prompt": "",
            "transcript": {
                "language": "en",
                "duration_s": 6.0,
                "text": "hello world",
                "segments": [{"start": 0.0, "end": 6.0, "words": [{"word": "hello", "start": 0.2, "end": 0.6}, {"word": "world", "start": 1.0, "end": 1.5}]}],
            },
        },
    )
    assert sess_resp.status_code == 201, sess_resp.text
    s1 = sess_resp.json()
    sid = s1["session_id"]

    # Stale hash rejected with 409
    stale = client.post(
        f"/api/v1/edit/unified/sessions/{sid}/draft",
        json={"version_id": s1["version_id"], "timeline_hash": "000000000000"},
    )
    assert stale.status_code == 409

    # Render v1 480p draft (does NOT approve or set rendered_full_mp4)
    dr1_resp = client.post(
        f"/api/v1/edit/unified/sessions/{sid}/draft",
        json={"version_id": s1["version_id"], "timeline_hash": s1["timeline_hash"], "short_side": 480},
    )
    assert dr1_resp.status_code == 200, dr1_resp.text
    dr1 = dr1_resp.json()
    assert dr1["ok"] is True
    assert dr1["strategy"] == "full_draft"
    assert dr1["rendered_full_mp4"] is False
    assert dr1["width"] == 360 and dr1["height"] == 640  # no upscale

    # Session still unapproved & rendered_full_mp4=False
    state_after = client.get(f"/api/v1/edit/unified/sessions/{sid}").json()
    assert state_after["approved_version_id"] is None
    assert state_after["rendered_full_mp4"] is False

    # Download & sanitized meta (no internal sha256 or fs paths exposed!)
    assert client.get(dr1["download_url"]).status_code == 200
    meta_resp = client.get(dr1["meta_url"])
    assert meta_resp.status_code == 200
    meta_json = meta_resp.json()
    assert "source_sha256" not in meta_json
    assert "output_sha256" not in meta_json
    assert "asset_fingerprints" not in meta_json

    # Strict cross-user isolation
    box["user"] = user_b
    assert client.get(dr1["download_url"]).status_code == 404
    assert client.get(dr1["meta_url"]).status_code == 404
    assert client.post(
        f"/api/v1/edit/unified/sessions/{sid}/draft",
        json={"version_id": s1["version_id"], "timeline_hash": s1["timeline_hash"]},
    ).status_code == 404
    box["user"] = user_a

    # Lock s1, patch s2 -> localized draft pickup reuses v1 draft!
    assert client.post(f"/api/v1/edit/unified/sessions/{sid}/lock", json={"scene_id": "s1", "locked": True}).status_code == 200
    rev = client.post(
        f"/api/v1/edit/unified/sessions/{sid}/revise",
        json={"scene_id": "s2", "params_patch": {"hero": "DraftTwo", "surface": "dark"}},
    )
    assert rev.status_code == 200
    s2 = rev.json()
    assert s2["version_id"] == "v2"

    # Pickup export blocked until approved!
    blocked_exp = client.post(
        f"/api/v1/edit/unified/sessions/{sid}/pickup",
        json={
            "mode": "export",
            "explicit_export": True,
            "version_id": s2["version_id"],
            "timeline_hash": s2["timeline_hash"],
            "base_artifact_id": dr1["draft_id"],
        },
    )
    assert blocked_exp.status_code == 409

    # Draft pickup succeeds with segment reuse!
    pu_resp = client.post(
        f"/api/v1/edit/unified/sessions/{sid}/pickup",
        json={
            "mode": "draft",
            "version_id": s2["version_id"],
            "timeline_hash": s2["timeline_hash"],
            "base_artifact_id": dr1["draft_id"],
            "base_version_id": s1["version_id"],
            "base_timeline_hash": s1["timeline_hash"],
            "short_side": 480,
        },
    )
    assert pu_resp.status_code == 200, pu_resp.text
    pu = pu_resp.json()
    assert pu["ok"] is True
    assert pu["strategy"] == "pickup_gop_copy"
    assert pu["dirty_scene_id"] == "s2"
    assert pu["frames_reused"] > 0
    assert pu["frames_rendered"] < pu["frames_written"]
    assert client.get(pu["download_url"]).status_code == 200
    # Original v1 draft still downloadable and untouched
    assert client.get(dr1["download_url"]).status_code == 200
