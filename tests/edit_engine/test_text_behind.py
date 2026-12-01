from __future__ import annotations

from pathlib import Path

from backend.pipeline.edit_cache import EditCache
from backend.pipeline.text_behind import apply_occlusion_gate, build_matte_ranges, select_hero_text
from composer.edit_document import build_edit_project
from schemas.edit import parse_edit_document, validate_edit_document


def _base() -> dict:
    return {
        "clip_id": "hero-demo",
        "fps": 30,
        "size": [1080, 1920],
        "duration": 5.0,
        "source": {"path": "missing.mp4", "sha256": "a" * 64},
        "layout_segments": [
            {
                "t0": 0.0,
                "t1": 5.0,
                "type": "single_face",
                "crops": [{"track_id": 1, "keyframes": [{"t": 0.0, "x": 0.1, "y": 0.0, "w": 0.8, "h": 1.0}]}],
            }
        ],
        "captions": [],
        "fx": [],
        "sfx": [],
        "meta": {"schema_version": "1.0.0", "hashes": {}},
    }


def test_optional_fields_are_backward_compatible():
    parsed = parse_edit_document(_base())
    assert parsed.hero_text == []
    assert parsed.matte_ranges == []


def test_contract_rejects_hero_on_non_single_face_and_failed_enabled_qc(tmp_path):
    doc = _base()
    doc["layout_segments"][0]["type"] = "blur_fit"
    doc["layout_segments"][0]["crops"] = []
    doc["hero_text"] = [{"t0": 1.0, "t1": 2.0, "word": "BUILD", "anim": "slam_scale", "color_idx": 0}]
    doc["matte_ranges"] = [
        {
            "t0": 1.0,
            "t1": 2.0,
            "enabled": True,
            "cutout_path": str(tmp_path / "cutout.webm"),
            "qc": {"accepted": False, "reason": "temporal_flicker"},
        }
    ]
    messages = validate_edit_document(doc)
    assert any("single_face" in message for message in messages)
    assert any("must pass QC" in message for message in messages)


def test_selector_is_transcript_aligned_spaced_and_layout_gated():
    transcript = {
        "words": [
            {"word": "Build", "start": 0.13, "end": 0.31},
            {"word": "future", "start": 1.0, "end": 1.3},
            {"word": "Scale", "start": 3.4, "end": 3.7},
            {"word": "Ignored", "start": 6.0, "end": 6.3},
        ]
    }
    layouts = [
        {"t0": 0.0, "t1": 5.0, "type": "single_face", "crops": []},
        {"t0": 5.0, "t1": 8.0, "type": "stack_2", "crops": []},
    ]
    heroes = select_hero_text(transcript, layouts, duration=8.0, fps=30)
    assert [hero["word"] for hero in heroes] == ["BUILD", "SCALE"]
    assert heroes[0]["t0"] == round(0.13 * 30) / 30
    assert heroes[1]["t0"] - heroes[0]["t0"] >= 3.0


def test_qc_and_occlusion_fail_closed():
    heroes = [{"t0": 1.0, "t1": 2.0, "word": "BUILD", "anim": "slam_scale", "color_idx": 0, "enabled": True}]
    assert apply_occlusion_gate(heroes, [
        {"t0": 1.0, "t1": 2.0, "enabled": False, "qc": {"accepted": False}}
    ])[0]["enabled"] is False
    heroes[0]["occlusion"] = 0.41
    assert apply_occlusion_gate(heroes, [
        {"t0": 1.0, "t1": 2.0, "enabled": True, "qc": {"accepted": True}}
    ])[0]["enabled"] is False


def test_composer_emits_sandwich_and_is_byte_identical(tmp_path):
    cutout = tmp_path / "cutout.webm"
    cutout.write_bytes(b"test-alpha-asset")
    doc = _base()
    doc["hero_text"] = [
        {"t0": 1.0, "t1": 2.0, "word": "BUILD", "anim": "slam_scale", "color_idx": 0}
    ]
    doc["matte_ranges"] = [
        {
            "t0": 1.0,
            "t1": 2.0,
            "cutout_path": str(cutout),
            "content_hash": "b" * 64,
            "qc": {"accepted": True, "reason": "ok", "sampled_frames": 30, "processing_seconds": 0.5},
        }
    ]
    assert validate_edit_document(doc) == []
    first = build_edit_project(doc, "text-behind", None, out_dir=tmp_path / "a")
    second = build_edit_project(doc, "text-behind", None, out_dir=tmp_path / "b")
    assert first.ok and second.ok
    a = Path(first.html_path).read_bytes()
    b = Path(second.html_path).read_bytes()
    assert a == b
    html = a.decode()
    assert html.index('id="layout-0"') < html.index('id="hero-layer"') < html.index('id="cutout-layer"') < html.index('id="cap-layer"')
    assert "BUILD" in html and '"slam_scale"' not in html  # compiled to concrete GSAP values
    assert '"scale": 1.4' in html and 'id="hero-0-in"' in html
    assert "Math.random(" not in html and "Date.now(" not in html


def test_build_matte_ranges_and_occlusion_placement_end_to_end(tmp_path):
    import cv2
    import numpy as np

    src = tmp_path / "src.mp4"
    writer = cv2.VideoWriter(str(src), cv2.VideoWriter_fourcc(*"mp4v"), 30.0, (360, 640))
    frame = np.zeros((640, 360, 3), dtype=np.uint8)
    for _ in range(18):
        writer.write(frame)
    writer.release()

    cache = EditCache(tmp_path / "cache")
    layouts = [
        {"t0": 0.0, "t1": 0.6, "type": "single_face", "crops": [{"track_id": 1, "keyframes": [{"t": 0.0, "x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0}]}]}
    ]

    def pillar_mask(rgb: np.ndarray) -> np.ndarray:
        h, w = rgb.shape[:2]
        m = np.zeros((h, w), dtype=np.float32)
        m[int(h * 0.14) : int(h * 0.96), int(w * 0.37) : int(w * 0.63)] = 1.0
        return m

    ranges, model, from_cache = build_matte_ranges(
        src,
        [{"t0": 0.0, "t1": 0.45}],
        layouts,
        clip_start=0.0,
        source_sha="d" * 64,
        cache=cache,
        fps=30,
        segmenter=pillar_mask,
        final_size=(360, 640),
        proxy_width=180,
    )
    assert model != "unavailable"
    assert from_cache is False
    assert len(ranges) == 1 and ranges[0]["enabled"] is True and ranges[0]["qc"]["accepted"] is True

    # Cached second call returns cache hit without re-running segmenter.
    ranges_cached, _, hit = build_matte_ranges(
        src,
        [{"t0": 0.0, "t1": 0.45}],
        layouts,
        clip_start=0.0,
        source_sha="d" * 64,
        cache=cache,
        fps=30,
        segmenter=lambda _rgb: (_ for _ in ()).throw(AssertionError("should hit cache")),
        final_size=(360, 640),
        proxy_width=180,
    )
    assert hit is True and ranges_cached[0]["qc"]["accepted"] is True

    heroes = [{"t0": 0.0, "t1": 0.45, "word": "BUILD", "anim": "slam_scale", "color_idx": 0, "enabled": True}]
    gated = apply_occlusion_gate(heroes, ranges, max_occlusion=0.40, configured_size=360, cache=cache)
    assert gated[0]["enabled"] is True
    assert gated[0]["occlusion"] <= 0.40

    # Wide full-torso blocker exceeds 40% occlusion everywhere -> fail closed.
    cache2 = EditCache(tmp_path / "cache2")

    def wall_mask(rgb: np.ndarray) -> np.ndarray:
        h, w = rgb.shape[:2]
        m = np.zeros((h, w), dtype=np.float32)
        m[int(h * 0.08) : int(h * 0.96), int(w * 0.12) : int(w * 0.88)] = 1.0
        return m

    wide_ranges, _, _ = build_matte_ranges(
        src,
        [{"t0": 0.0, "t1": 0.45}],
        layouts,
        clip_start=0.0,
        source_sha="e" * 64,
        cache=cache2,
        fps=30,
        segmenter=wall_mask,
        final_size=(360, 640),
        proxy_width=180,
    )
    assert wide_ranges[0]["enabled"] is True
    blocked = apply_occlusion_gate(heroes, wide_ranges, max_occlusion=0.40, configured_size=360, cache=cache2)
    assert blocked[0]["enabled"] is False and blocked[0]["occlusion"] > 0.40
