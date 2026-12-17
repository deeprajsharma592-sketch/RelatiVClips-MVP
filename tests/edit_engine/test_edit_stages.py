"""Stage runner: cheap-first events, cache hits on the second run, no failure cache."""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.pipeline.edit_cache import EditCache
from backend.pipeline.edit_stages import ClipWindow, Providers, run_edit_stages
from backend.pipeline.events import STAGE_NAMES, EventBus
from schemas.edit import validate_edit_document

FIXTURE = Path(__file__).resolve().parents[2] / "data" / "fixtures" / "sample_5s.mp4"


def fake_transcript() -> dict:
    return {
        "language": "en",
        "duration_s": 5.0,
        "segments": [
            {
                "start": 0.2,
                "end": 0.9,
                "text": "nobody told me",
                "words": [
                    {"word": "nobody", "start": 0.2, "end": 0.45},
                    {"word": "told", "start": 0.45, "end": 0.65},
                    {"word": "me", "start": 0.65, "end": 0.9},
                ],
            }
        ],
    }


def fake_layout(clip: ClipWindow, transcript: dict, progress) -> dict:
    return {
        "layout_segments": [
            {
                "t0": 0.0,
                "t1": clip.duration,
                "type": "single_face",
                "crops": [
                    {
                        "track_id": 1,
                        "keyframes": [
                            {"t": 0.0, "x": 0.32, "y": 0.08, "w": 0.36, "h": 0.62},
                            {"t": clip.duration, "x": 0.32, "y": 0.08, "w": 0.36, "h": 0.62},
                        ],
                    }
                ],
            }
        ],
        "detections": [{"track_id": 1, "confidence": 0.9}],
        "provenance": "test",
    }


@pytest.fixture
def clip():
    if not FIXTURE.is_file():
        pytest.skip("run python scripts/make_fixtures.py first")
    return ClipWindow(
        clip_id="demo_01",
        source_path=str(FIXTURE),
        start=0.0,
        end=5.0,
        proxy_path=str(FIXTURE),  # skip ffmpeg proxy generation in unit tests
    )


@pytest.fixture
def providers():
    return Providers(
        transcript=lambda clip, progress: fake_transcript(),
        layout=fake_layout,
    )


def test_stage_order_cache_hits_and_valid_document(tmp_path, clip, providers):
    cache = EditCache(tmp_path / "cache")
    bus = EventBus()

    cold = run_edit_stages(clip, run_id="cold", cache=cache, bus=bus, providers=providers)
    assert cold.ok is True, cold.errors
    assert validate_edit_document(cold.document) == []
    emitted = [event.stage for event in bus.history("cold")]
    assert [stage for stage in emitted if stage in STAGE_NAMES] == [
        "clip_selected",
        "transcribed",
        "layout_ready",
        "captions_ready",
        "fx_ready",
        "preview_ready",
    ]
    assert emitted.index("layout_ready") < emitted.index("hero_text_ready") < emitted.index("matte_started")
    assert emitted.index("matte_started") < emitted.index("captions_ready") < emitted.index("fx_ready")
    assert "matte_ready" in emitted and emitted.index("matte_ready") < emitted.index("preview_ready")
    assert cold.document["meta"]["hashes"]["transcript"]
    assert cold.document["meta"]["hashes"]["layout"]
    assert cold.document["meta"]["hashes"]["detections"]
    assert cold.document["captions"]
    assert cold.document["fx"]
    assert Path(cold.preview_path).is_file()
    assert Path(cold.preview_path).read_text().count('"layout_segments"') == 1

    warm_bus = EventBus()
    warm = run_edit_stages(clip, run_id="warm", cache=cache, bus=warm_bus, providers=providers)
    assert warm.ok is True, warm.errors
    for stage in ("transcribed", "layout_ready", "captions_ready", "fx_ready"):
        timing = warm.timing(stage)
        assert timing is not None and timing.cached is True, stage
        assert timing.compute_seconds == 0.0
    assert warm.document == cold.document
    assert warm.preview_path == cold.preview_path
    stats = cache.stats()
    assert stats["hits"] > 0
    assert stats["entries"] >= 5


def test_failure_is_not_cached_and_a_retry_recomputes(tmp_path, clip):
    cache = EditCache(tmp_path / "cache")
    calls = {"n": 0}

    def flaky(clip, progress):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("whisper failed")
        return fake_transcript()

    providers = Providers(transcript=flaky, layout=fake_layout)
    failed = run_edit_stages(clip, run_id="fail", cache=cache, bus=EventBus(), providers=providers)
    assert failed.ok is False
    assert "whisper failed" in failed.errors[0]
    # The failed stage committed nothing: no transcript entry exists.
    assert cache.stats()["entries"] == 0

    retried = run_edit_stages(clip, run_id="retry", cache=cache, bus=EventBus(), providers=providers)
    assert retried.ok is True
    assert calls["n"] == 2


def test_default_layout_is_safe_blur_fit(tmp_path, clip):
    cache = EditCache(tmp_path / "cache")
    providers = Providers(transcript=lambda clip, progress: fake_transcript())
    result = run_edit_stages(clip, run_id="fallback", cache=cache, bus=EventBus(), providers=providers)
    assert result.ok is True, result.errors
    segment = result.document["layout_segments"][0]
    assert segment["type"] == "blur_fit"
    assert segment["crops"] == []
    assert validate_edit_document(result.document) == []


def test_finalize_caption_group_keeps_words_strictly_ordered():
    from backend.pipeline.edit_stages import _finalize_caption_group

    cfg = {"anim": {"in": "pop", "out": "pop"}, "words_per_group": {"max_chars": 18}}
    group = _finalize_caption_group(
        "clip",
        [
            {"w": "nobody", "t0": 0.20, "t1": 0.45},
            {"w": "told", "t0": 0.30, "t1": 0.55},
            {"w": "me", "t0": 0.40, "t1": 0.70},
        ],
        0.0,
        0.9,
        cfg,
        "p1",
    )

    words = group["words"]
    assert [word["w"] for word in words] == ["nobody", "told", "me"]
    assert all(words[i]["t0"] >= words[i - 1]["t1"] - 1e-9 for i in range(1, len(words)))


def test_synced_words_without_segments_skip_audio_extraction():
    from backend.pipeline.edit_stages import default_transcript_provider
    words = [{"w": "Aaj", "t0": .1, "t1": .6}]
    clip = ClipWindow("words", "missing.mp4", end=1, transcript={"words": words})
    provided = default_transcript_provider(clip, lambda message: pytest.fail(message))
    assert provided == clip.transcript
    assert provided["words"] is not words
