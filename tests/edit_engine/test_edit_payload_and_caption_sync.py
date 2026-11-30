"""Regression tests: Hyperframes payload on the captions path + caption sync.

Two production defects are covered here:

1. ``backend.pipeline.edit_payload.build_edit_engine_payload`` used to return
   ``None`` for every YouTube-captions clip (caption cue dicts carry
   ``{start, end, text}``, never ``words``), so ``renderer.render_clip`` saw an
   empty ``clip["edit_engine"]["transcript"]["words"]`` and silently skipped the
   Hyperframes bridge. Caption-only transcripts must now yield estimated word
   timings, clearly logged, so the bridge can engage.
2. ``backend.captioning.sync._detect_speech_intervals`` raised
   ``TypeError: can only assign an iterable`` (Python < 3.14 wording; 3.14 says
   "must assign iterable to extended slice") on every clip whose audio had a
   short mid-sentence pause, which killed energy-aligned caption sync.
"""
from __future__ import annotations

import array
import logging
import math
import struct
import wave
from pathlib import Path

import pytest

from backend.captioning import sync as caption_sync
from backend.pipeline.edit_payload import (
    WORD_TIMING_CAPTION,
    WORD_TIMING_ESTIMATED,
    WORD_TIMING_TRANSCRIPT,
    build_edit_engine_payload,
)


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #

def _caption_clip() -> dict:
    """A clip whose transcript came from YouTube captions: cues, no words."""
    return {
        "start": 731.0,
        "end": 773.0,
        "duration_s": 42.0,
        "transcript": {
            "segments": [
                {"start": 731.0, "end": 734.5, "text": "so here is the thing nobody tells you"},
                {"start": 735.2, "end": 738.0, "text": "it only gets easier after the third try"},
                {"start": 800.0, "end": 801.0, "text": "outside the clip window"},
            ]
        },
    }


def _whisper_clip() -> dict:
    return {
        "start": 100.0,
        "end": 112.0,
        "duration_s": 12.0,
        "transcript": {
            "segments": [
                {
                    "start": 100.0,
                    "end": 101.0,
                    "text": "hello world",
                    "words": [
                        {"word": "hello", "start": 100.0, "end": 100.4},
                        {"word": "world", "start": 100.5, "end": 101.0},
                    ],
                }
            ]
        },
    }


def _write_bursts_wav(path: Path, bursts: list[tuple[float, float]], sr: int = 16000) -> Path:
    """Write a mono 16-bit WAV with sine bursts at absolute (start_s, end_s)."""
    samples: list[int] = []
    cursor = 0.0
    for start_s, end_s in bursts:
        samples.extend([0] * max(0, int(sr * (start_s - cursor))))
        samples.extend(
            int(0.4 * 32767 * math.sin(2 * math.pi * 220 * i / sr))
            for i in range(int(sr * (end_s - start_s)))
        )
        cursor = end_s
    samples.extend([0] * int(sr * 0.3))
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sr)
        handle.writeframes(struct.pack(f"<{len(samples)}h", *samples))
    return path


# --------------------------------------------------------------------------- #
# payload builder
# --------------------------------------------------------------------------- #

def test_payload_keeps_real_word_timings():
    payload = build_edit_engine_payload(_whisper_clip(), {}, "e2e_agent_01", 1)

    assert payload is not None
    assert payload["word_timing_source"] == WORD_TIMING_TRANSCRIPT
    assert [w["word"] for w in payload["transcript"]["words"]] == ["hello", "world"]
    assert payload["transcript"]["words"][0]["start"] == 0.0
    assert payload["transcript"]["words"][1]["end"] == 1.0
    assert payload["story_plan"]["duration_s"] == 12.0


def test_payload_estimates_words_when_captions_have_no_words(caplog):
    clip = _caption_clip()
    with caplog.at_level(logging.WARNING, logger="backend.pipeline.edit_payload"):
        payload = build_edit_engine_payload(clip, {}, "e2e_agent_01", 2)

    assert payload is not None, "caption-only clips must still reach the bridge"
    assert payload["word_timing_source"] == WORD_TIMING_ESTIMATED
    words = payload["transcript"]["words"]
    assert words, "estimated words must be non-empty"

    # Text of both in-window cues is preserved, the out-of-window cue is dropped.
    text = " ".join(w["word"] for w in words)
    assert "nobody" in text and "easier" in text
    assert "outside" not in text

    # Clip-relative, ordered, inside [0, duration].
    starts = [w["start"] for w in words]
    assert starts == sorted(starts)
    assert starts[0] == 0.0
    assert all(0.0 <= w["start"] < w["end"] <= 42.0 for w in words)

    # Estimation is logged once, with a reason a run can be diagnosed from.
    messages = [r.getMessage() for r in caplog.records]
    assert any("no word-level timings" in m and "estimated" in m for m in messages)


def test_payload_falls_back_to_caption_text(monkeypatch):
    clip = {
        "start": 10.0,
        "end": 20.0,
        "duration_s": 10.0,
        "caption": "this is the whole caption",
        "transcript": {"segments": []},
    }
    payload = build_edit_engine_payload(clip, {}, "e2e_agent_01", 3)

    assert payload is not None
    assert payload["word_timing_source"] == WORD_TIMING_CAPTION
    assert [w["word"] for w in payload["transcript"]["words"]][:3] == ["this", "is", "the"]


def test_payload_returns_none_for_short_clip():
    clip = {"start": 0.0, "end": 2.0, "duration_s": 2.0, "transcript": {"segments": [
        {"start": 0.0, "end": 2.0, "text": "too short"},
    ]}}
    assert build_edit_engine_payload(clip, {}, "e2e_agent_01", 4) is None


def test_payload_returns_none_without_any_text():
    clip = {"start": 0.0, "end": 30.0, "duration_s": 30.0, "transcript": {"segments": []}}
    assert build_edit_engine_payload(clip, {}, "e2e_agent_01", 5) is None


def test_payload_story_plan_is_valid():
    from schemas.validate import validate_document

    payload = build_edit_engine_payload(_caption_clip(), {}, "e2e_agent_01", 2)
    assert validate_document(payload["story_plan"], "StoryPlan") == []
    roles = [segment["role"] for segment in payload["story_plan"]["segments"]]
    assert roles[0] == "hook"
    assert roles[-1] == "cta"


# --------------------------------------------------------------------------- #
# caption audio sync
# --------------------------------------------------------------------------- #

def test_detect_speech_intervals_bridges_short_gap(tmp_path):
    """The exact TypeError from the production run: 120ms pause < 220ms bridge."""
    wav = _write_bursts_wav(
        tmp_path / "short_gap.wav",
        [(0.0, 0.5), (0.62, 1.12), (1.72, 2.12)],
    )

    intervals, total = caption_sync._detect_speech_intervals(wav)

    assert total > 2.0
    assert intervals, "speech bursts must be detected"
    # The short pause is bridged, so burst 1 and 2 form one interval.
    assert intervals[0][1] > 1.0


def test_detect_speech_intervals_multiple_bursts(tmp_path):
    wav = _write_bursts_wav(tmp_path / "two.wav", [(0.0, 0.5), (1.5, 2.0)])
    intervals, _ = caption_sync._detect_speech_intervals(wav)

    assert len(intervals) == 2
    assert intervals[1][0] > intervals[0][1]


def test_energy_align_words_does_not_raise(tmp_path):
    wav = _write_bursts_wav(tmp_path / "align.wav", [(0.1, 0.6), (0.72, 1.4)])
    words = [
        {"w": "hello", "start": 0.2, "end": 0.6},
        {"w": "there", "start": 0.8, "end": 1.2},
    ]

    aligned = caption_sync._energy_align_words(words, wav, 2.0)

    assert aligned, "aligned words must survive"
    assert aligned[0]["start"] >= 0.0


def test_sync_clip_captions_to_audio_uses_energy_alignment(tmp_path, monkeypatch):
    """Full sync path with Whisper unavailable: must return energy_aligned, not warn."""
    wav = _write_bursts_wav(tmp_path / "clip.wav", [(0.1, 0.7), (0.85, 1.5)])
    clip = {
        "start": 100.0,
        "end": 102.0,
        "duration_s": 2.0,
        "transcript": {"segments": [
            {"start": 100.0, "end": 101.0, "text": "hello there"},
        ]},
    }

    monkeypatch.setattr(caption_sync, "_extract_sync_wav", lambda *a, **k: wav)
    monkeypatch.setattr(caption_sync, "_transcribe_wav_words", lambda *a, **k: None)

    warnings: list[str] = []
    monkeypatch.setattr(
        caption_sync.log, "warning",
        lambda msg, *args, **kwargs: warnings.append(msg % args if args else msg),
    )

    mode = caption_sync.sync_clip_captions_to_audio(clip, wav, "e2e_agent_01", 2, duration_s=2.0)

    assert mode == "energy_aligned"
    assert clip["caption_sync_source"] == "energy_aligned"
    assert clip["caption_words_relative"] is True
    assert clip["words"], "sync must populate clip words"
    assert not any("Caption audio sync failed" in w for w in warnings)


# --------------------------------------------------------------------------- #
# renderer bridge gate (the defect that skipped Hyperframes in production)
# --------------------------------------------------------------------------- #

def _source_mp4(tmp_path: Path) -> Path:
    import subprocess

    from backend.utils.config import FFMPEG_PATH

    out = tmp_path / "source.mp4"
    subprocess.run(
        [
            FFMPEG_PATH, "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "testsrc=size=320x240:rate=15:duration=8",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=8",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-shortest", str(out),
        ],
        check=True,
        timeout=120,
    )
    return out


def _bridge_clip() -> dict:
    return {
        "start": 1.0,
        "end": 6.0,
        "duration_s": 5.0,
        "caption": "hello there friend",
        "transcript": {"segments": [
            {"start": 1.0, "end": 3.0, "text": "hello there friend"},
            {"start": 3.2, "end": 6.0, "text": "this is the payoff"},
        ]},
    }


def _isolate_renderer(monkeypatch, tmp_path):
    import backend.pipeline.renderer as renderer

    outputs = tmp_path / "outputs"
    temp = tmp_path / "temp"
    outputs.mkdir()
    temp.mkdir()
    monkeypatch.setattr(renderer, "OUTPUTS_DIR", outputs)
    monkeypatch.setattr(renderer, "TEMP_DIR", temp)
    # Never let a test resolve the real Hyperframes CLI (npx may download it).
    monkeypatch.setattr(renderer, "_HYPERFRAMES_CLI_STATE", {"checked": None, "reason": None})
    monkeypatch.setattr(renderer, "_hyperframes_cli_problem", lambda: None)
    return renderer, outputs, temp


def _stub_legacy_path(monkeypatch, renderer):
    """Keep the disabled/no-payload cases fast: no framing models, no ASS fonts."""

    def _fail_framing(*_args, **_kwargs):
        raise RuntimeError("framing engine not stubbed for this test")

    def _copy_cmd(video_path, output_path, *_args, **_kwargs):
        return [
            renderer.FFMPEG_PATH, "-y", "-hide_banner", "-loglevel", "error",
            "-ss", "1", "-i", str(video_path), "-t", "5",
            "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(output_path),
        ]

    import framing.run as framing_run

    monkeypatch.setattr(framing_run, "run_pipeline", _fail_framing)
    monkeypatch.setattr(renderer, "generate_viral_ass_subtitles", lambda *a, **k: None)
    monkeypatch.setattr(renderer, "build_ffmpeg_command", _copy_cmd)


def _fake_framed_pipeline(monkeypatch, tmp_path, hf_calls, editor_calls=None):
    import shutil
    import framing.run as framing_run
    import backend.captioning.sync as sync
    import backend.pipeline.renderer as renderer
    import editor

    def _run_pipeline(clip_path, output_path, workdir, **_kwargs):
        shutil.copyfile(clip_path, output_path)
        return {"layout_decision": {"mode": "portrait", "context_position": "top"}}

    def _render_framed_hf(clip, clip_id, duration, framed_path, output_path, project_dir):
        payload = clip.get("edit_engine") or {}
        words = clip.get("caption_words") or clip.get("words") or (payload.get("transcript") or {}).get("words") or []
        hf_calls.append({"clip_id": clip_id, "framed_path": str(framed_path), "words": words})
        if not words and not clip.get("edl_override"):
            raise RuntimeError("clip has no word timings for HyperFrames")
        if editor_calls is not None:
            editor_calls.append({"clip_id": clip_id, "words": words})
        shutil.copyfile(framed_path, output_path)
        clip["hyperframes_rendered"] = True

    monkeypatch.setattr(framing_run, "run_pipeline", _run_pipeline)
    monkeypatch.setattr(sync, "sync_clip_captions_to_audio", lambda *a, **kw: "original")
    monkeypatch.setattr(renderer, "generate_viral_ass_subtitles", lambda *a, **k: None)
    monkeypatch.setattr(renderer, "_render_framed_hyperframes", _render_framed_hf)
    monkeypatch.setattr(
        editor,
        "generate_edl",
        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("generate_edl should not run when skipped")),
    )


def test_render_clip_engages_bridge_when_payload_is_present(tmp_path, monkeypatch, capsys):
    renderer, outputs, _temp = _isolate_renderer(monkeypatch, tmp_path)
    monkeypatch.setenv("HYPERFRAMES_ENABLED", "1")
    calls: list[dict] = []
    _fake_framed_pipeline(monkeypatch, tmp_path, calls)

    source = _source_mp4(tmp_path)
    clip = _bridge_clip()
    payload = build_edit_engine_payload(clip, {}, "e2e_agent_01", 1)
    assert payload is not None
    clip["edit_engine"] = payload

    result = renderer.render_clip(
        str(source), clip, 1, video_id="local", task_id="e2e_agent_01",
    )

    assert calls, "framed HyperFrames path must run for a payload-carrying clip"
    assert calls[0]["words"], "HyperFrames must receive word timings"
    assert result is not None and (outputs / "local_1_1s.mp4").exists()
    assert result["hyperframes_rendered"] is True


def test_render_clip_logs_skip_when_payload_is_absent(tmp_path, monkeypatch, capsys):
    renderer, outputs, _temp = _isolate_renderer(monkeypatch, tmp_path)
    monkeypatch.setenv("HYPERFRAMES_ENABLED", "1")
    calls: list[dict] = []
    editor_calls: list[dict] = []
    _fake_framed_pipeline(monkeypatch, tmp_path, calls, editor_calls=editor_calls)

    source = _source_mp4(tmp_path)
    clip = {"start": 1.0, "end": 6.0, "duration_s": 5.0}

    result = renderer.render_clip(str(source), clip, 2, video_id="local", task_id="e2e_agent_01")

    assert not editor_calls, "missing word timings must not invoke editor/EDL generation"
    assert result is not None and (outputs / "local_2_1s.mp4").exists()
    assert result["hyperframes_rendered"] is False


def test_render_clip_logs_skip_when_bridge_disabled(tmp_path, monkeypatch, capsys):
    renderer, outputs, _temp = _isolate_renderer(monkeypatch, tmp_path)
    monkeypatch.setenv("HYPERFRAMES_ENABLED", "0")
    calls: list[dict] = []
    _fake_framed_pipeline(monkeypatch, tmp_path, calls)

    source = _source_mp4(tmp_path)
    clip = _bridge_clip()
    clip["edit_engine"] = build_edit_engine_payload(clip, {}, "e2e_agent_01", 3)

    result = renderer.render_clip(str(source), clip, 3, video_id="local", task_id="e2e_agent_01")

    out = capsys.readouterr().out
    assert not calls
    assert "Hyperframes skipped for clip 3: HYPERFRAMES_ENABLED disabled" in out
    assert result is not None and (outputs / "local_3_1s.mp4").exists()
    assert result["hyperframes_rendered"] is False


def test_render_clip_logs_skip_when_cli_preflight_fails(tmp_path, monkeypatch, capsys):
    """Node 18 on the prod box: the CLI exits non-zero, so do not spend an EDL."""
    renderer, outputs, _temp = _isolate_renderer(monkeypatch, tmp_path)
    monkeypatch.setenv("HYPERFRAMES_ENABLED", "1")
    monkeypatch.setattr(
        renderer,
        "_hyperframes_cli_problem",
        lambda: "HyperFrames requires Node.js >= 22 (current: 18.19.1).",
    )
    calls: list[dict] = []
    _fake_framed_pipeline(monkeypatch, tmp_path, calls)

    source = _source_mp4(tmp_path)
    clip = _bridge_clip()
    clip["edit_engine"] = build_edit_engine_payload(clip, {}, "e2e_agent_01", 4)

    result = renderer.render_clip(str(source), clip, 4, video_id="local", task_id="e2e_agent_01")

    out = capsys.readouterr().out
    assert not calls, "a broken CLI must not cost an editor call"
    assert (
        "Hyperframes skipped for clip 4: hyperframes CLI unavailable "
        "(HyperFrames requires Node.js >= 22"
    ) in out
    assert result is not None and (outputs / "local_4_1s.mp4").exists()
    assert result["hyperframes_rendered"] is False


def test_hyperframes_cli_preflight_reports_runtime_error(monkeypatch, capsys):
    import sys

    import backend.pipeline.renderer as renderer

    monkeypatch.setattr(renderer, "_HYPERFRAMES_CLI_STATE", {"checked": None, "reason": None})

    reason = renderer._hyperframes_cli_problem(
        [
            sys.executable, "-c",
            "import sys; sys.stderr.write('HyperFrames requires Node.js >= 22\\n'); sys.exit(1)",
        ]
    )

    assert reason == "HyperFrames requires Node.js >= 22"
    assert "Hyperframes CLI preflight failed" in capsys.readouterr().out

    # Cached: a second clip must not spawn the CLI again.
    monkeypatch.setattr(renderer, "subprocess", None)
    assert renderer._hyperframes_cli_problem() == reason


def test_hyperframes_cli_preflight_passes_for_working_cli(monkeypatch):
    import sys

    import backend.pipeline.renderer as renderer

    monkeypatch.setattr(renderer, "_HYPERFRAMES_CLI_STATE", {"checked": None, "reason": None})

    assert renderer._hyperframes_cli_problem([sys.executable, "--version"]) is None

