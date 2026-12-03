"""Unit tests for Phase 4 Media Understanding (CreativeContextPacket + builders)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from backend.pipeline.media_understanding import (
    build_audio_context,
    build_creative_context_from_payload,
    build_creative_context_packet,
    build_semantic_beats,
    build_subject_tracks,
    normalize_transcript_words,
    parse_ffmpeg_metadata,
)
from schemas.media_context import (
    MEDIA_CONTEXT_SCHEMA_VERSION,
    CreativeContextPacket,
    SemanticBeat,
)


def _sample_words() -> list[dict]:
    return [
        {"word": "Why", "start": 0.0, "end": 0.25},
        {"word": "did", "start": 0.26, "end": 0.45},
        {"word": "nobody", "start": 0.46, "end": 0.85},
        {"word": "tell", "start": 0.86, "end": 1.1},
        {"word": "you?", "start": 1.11, "end": 1.55},
        # 0.9s dramatic pause -> splits beat & creates silence cue
        {"word": "Actually,", "start": 2.45, "end": 2.95},
        {"word": "the", "start": 2.96, "end": 3.1},
        {"word": "secret", "start": 3.11, "end": 3.55},
        {"word": "cost", "start": 3.56, "end": 3.9},
        {"word": "10", "start": 3.91, "end": 4.2},
        {"word": "million!", "start": 4.21, "end": 4.8},
        # 0.6s pause -> final CTA beat
        {"word": "Follow", "start": 5.4, "end": 5.8},
        {"word": "for", "start": 5.81, "end": 6.0},
        {"word": "part", "start": 6.01, "end": 6.3},
        {"word": "2.", "start": 6.31, "end": 6.6},
    ]


def _sample_framing() -> dict:
    return {
        "layout_segments": [
            {
                "t0": 0.0,
                "t1": 3.5,
                "type": "single_face",
                "crops": [
                    {
                        "track_id": 1,
                        "keyframes": [
                            {"t": 0.0, "x": 0.3, "y": 0.15, "w": 0.4, "h": 0.5},
                            {"t": 3.0, "x": 0.32, "y": 0.16, "w": 0.4, "h": 0.5},
                        ],
                    }
                ],
            },
            {
                "t0": 3.5,
                "t1": 7.0,
                "type": "stack_2",
                "crops": [
                    {
                        "track_id": 1,
                        "keyframes": [
                            {"t": 3.5, "x": 0.25, "y": 0.1, "w": 0.35, "h": 0.45},
                        ],
                    },
                    {
                        "track_id": 2,
                        "keyframes": [
                            {"t": 3.5, "x": 0.55, "y": 0.65, "w": 0.3, "h": 0.3},
                        ],
                    },
                ],
            },
        ],
        "frame_stats": [
            {"t": 1.0, "brightness": 0.62, "contrast": 0.48, "dominant_colors": ["#112233"]},
            {"t": 4.5, "brightness": 0.74, "contrast": 0.55, "motion": 0.52},
        ],
    }


def _sample_audio() -> dict:
    return {
        "mean_energy": 0.12,
        "bpm": 124.0,
        "peaks": [{"timestamp": 4.3, "energy_score": 0.48, "relative_to_mean": 4.0}],
        "steep_peaks": [{"timestamp": 4.25, "energy_score": 0.45, "relative_to_mean": 3.75, "score": 1.8}],
        "valleys": [{"valley_start": 1.6, "valley_end": 2.4, "depth": 0.85, "score": 0.9}],
        "beats": [0.5, 1.0, 1.5, 2.0, 4.25],
    }


def _sample_ffprobe() -> dict:
    return {
        "format": {"duration": "7.0", "filename": "/tmp/clip.mp4"},
        "streams": [
            {
                "codec_type": "video",
                "width": 1080,
                "height": 1920,
                "avg_frame_rate": "30000/1001",
                "codec_name": "h264",
            },
            {
                "codec_type": "audio",
                "sample_rate": "48000",
                "codec_name": "aac",
            },
        ],
    }


def test_deterministic_packet_build_and_roundtrip():
    pkt_a = build_creative_context_packet(
        clip_id="clip_demo_01",
        words=_sample_words(),
        framing_data=_sample_framing(),
        audio_data=_sample_audio(),
        ffmpeg_meta=_sample_ffprobe(),
    )
    pkt_b = build_creative_context_packet(
        clip_id="clip_demo_01",
        words=_sample_words(),
        framing_data=_sample_framing(),
        audio_data=_sample_audio(),
        ffmpeg_meta=_sample_ffprobe(),
    )

    assert pkt_a.schema_version == MEDIA_CONTEXT_SCHEMA_VERSION
    assert pkt_a.model_dump_json() == pkt_b.model_dump_json()

    reloaded = CreativeContextPacket.model_validate_json(pkt_a.model_dump_json())
    assert reloaded == pkt_a


def test_schema_rejects_unknown_fields_and_invalid_time_ranges():
    with pytest.raises(ValidationError):
        SemanticBeat(beat_id="b0", t0=2.0, t1=1.0, text="bad")

    pkt = build_creative_context_packet(clip_id="c1", duration_s=5.0)
    raw = pkt.model_dump()
    raw["unexpected_key"] = 123
    with pytest.raises(ValidationError):
        CreativeContextPacket.model_validate(raw)


def test_ffmpeg_ffprobe_metadata_parsing():
    meta = parse_ffmpeg_metadata(_sample_ffprobe())
    assert meta.duration_s == 7.0
    assert meta.width == 1080
    assert meta.height == 1920
    assert abs(meta.fps - 29.97) < 0.01
    assert meta.has_audio is True
    assert meta.sample_rate == 48000
    assert meta.codec == "h264"
    assert meta.source_path == "/tmp/clip.mp4"


def test_transcript_normalization_supports_whisper_caption_and_segments():
    whisper = normalize_transcript_words([{"word": "Hello", "start": 0.1, "end": 0.5}])
    caption = normalize_transcript_words([{"w": "Hello", "t0": 0.1, "t1": 0.5}])
    assert whisper == caption == [{"text": "Hello", "t0": 0.1, "t1": 0.5}]

    from_segs = normalize_transcript_words(
        {"segments": [{"start": 1.0, "end": 2.0, "text": "Two words"}]},
        duration_s=5.0,
    )
    assert len(from_segs) == 2
    assert from_segs[0]["text"] == "Two"
    assert from_segs[1]["text"] == "words"
    assert from_segs[0]["t0"] >= 1.0
    assert from_segs[1]["t1"] <= 2.0


def test_semantic_beats_hook_payoff_and_valley_to_peak():
    words = normalize_transcript_words(_sample_words(), duration_s=7.0)
    audio = build_audio_context(_sample_audio(), duration_s=7.0, words=words)
    beats = build_semantic_beats(words, audio=audio, duration_s=7.0)

    assert len(beats) == 3
    assert beats[0].role == "hook"
    assert beats[1].role in ("reveal", "escalation")
    assert beats[2].role == "cta"
    assert "secret" in beats[1].keywords

    pkt = build_creative_context_packet(
        clip_id="arc_test",
        words=words,
        audio_data=_sample_audio(),
        duration_s=7.0,
    )
    assert pkt.hook_payoff.hook is not None
    assert pkt.hook_payoff.hook.t0 == 0.0
    assert pkt.hook_payoff.payoff is not None
    assert pkt.hook_payoff.has_valley_to_peak is True
    assert "valley_to_peak_arc" in pkt.summary_tags
    assert "beat_synced" in pkt.summary_tags


def test_subject_tracks_pixel_boxes_primary_and_safe_zone():
    # Pixel bbox detections on a 1080x1920 frame
    tracks = build_subject_tracks(
        {
            "detections": [
                {
                    "track_id": 4,
                    "label": "guest",
                    "boxes": [{"t": 0.5, "bbox": [100, 1200, 500, 1700], "confidence": 0.9}],
                },
                {
                    "track_id": 1,
                    "label": "host",
                    "boxes": [
                        {"t": 0.0, "bbox": [200, 200, 700, 900], "confidence": 0.95},
                        {"t": 3.0, "bbox": [220, 210, 720, 910], "confidence": 0.92},
                    ],
                },
            ]
        },
        width=1080,
        height=1920,
    )
    assert len(tracks) == 2
    by_id = {t.track_id: t for t in tracks}
    assert by_id[1].is_primary is True
    assert by_id[4].is_primary is False
    assert by_id[1].safe_text_zone == "bottom"
    # Guest sits low in frame (y=1200..1700 / 1920 -> center ~0.75) -> safe text zone is top
    assert by_id[4].safe_text_zone == "top"


def test_visual_scenes_and_payload_adapter():
    payload = {
        "story_plan": {"clip_id": "yt_abc_0_10", "duration_s": 7.0},
        "source_duration_s": 7.0,
        "transcript": {"words": _sample_words()},
    }
    pkt = build_creative_context_from_payload(
        payload,
        framing_data=_sample_framing(),
        audio_data=_sample_audio(),
        ffmpeg_meta=_sample_ffprobe(),
    )
    assert pkt.clip_id == "yt_abc_0_10"
    assert pkt.primary_subject_id == 1
    assert len(pkt.visual_scenes) == 2
    assert pkt.visual_scenes[0].layout_type == "single_face"
    assert pkt.visual_scenes[1].layout_type == "stack_2"
    assert pkt.visual_scenes[1].subject_count == 2
    assert pkt.visual_scenes[1].motion_intensity >= 0.5
    assert pkt.word_count == len(_sample_words())


def test_transcript_gap_infers_silence_when_audio_absent():
    words = normalize_transcript_words(_sample_words(), duration_s=7.0)
    audio = build_audio_context(audio_data=None, duration_s=7.0, words=words, silence_gap_s=0.7)
    assert len(audio.silences) == 1
    assert audio.silences[0].t0 == 1.55
    assert audio.silences[0].t1 == 2.45
    assert audio.speech_ratio > 0.0
