"""Regression tests for source-relative timing in the upload editor."""
import json
from pathlib import Path

import pytest

from backend.pipeline.unified_edit import semantic_vision as vision
from backend.services import unified_transcription as tx


def test_whisper_cpp_uses_word_offsets_and_invalidates_legacy_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIFIED_TRANSCRIPT_CACHE_DIR", str(tmp_path))
    (tmp_path / "demo.json").write_text('{"text":"legacy interpolated words"}')
    monkeypatch.setattr(tx.importlib.util, "find_spec", lambda name: None)
    monkeypatch.setattr(tx, "_find_whisper_cpp", lambda: (Path("cli"), Path("model")))
    monkeypatch.setattr(tx, "_extract_wav_16k", lambda *_: None)
    entries = [
        {"text": " Meet", "offsets": {"from": 120, "to": 300}},
        {"text": " Chirag", "offsets": {"from": 1040, "to": 1590}},
    ]

    def run(args, **kwargs):
        assert args[args.index("-ml") + 1] == "1" and "-sow" in args
        Path(args[args.index("-of") + 1] + ".json").write_text(json.dumps({"transcription": entries}))

    monkeypatch.setattr(tx.subprocess, "run", run)
    result = tx.transcribe_media_cached("demo.mp4", sha256="demo")
    assert not result["cache_hit"]
    assert result["segments"][0]["words"][1] == {"word": "Chirag", "start": 1.04, "end": 1.59}
    entries[0]["text"] = " Meet Chirag"
    assert tx.transcribe_media_cached("demo.mp4", sha256="demo")["cache_hit"]
    with pytest.raises(tx.TranscriptionUnavailableError, match="timed words"):
        tx.transcribe_media_cached("other.mp4", sha256="other")


def test_vision_uses_each_trimmed_source_and_rebinds_cached_ids(tmp_path, monkeypatch):
    a, b = tmp_path / "a.mp4", tmp_path / "b.mp4"
    a.write_bytes(b"a")
    b.write_bytes(b"b")
    calls = []

    def extract(path, t):
        calls.append((path, t))
        return b"jpeg"

    monkeypatch.setattr(vision, "_extract_jpeg_frame", extract)

    def observe(second_id, offset=4, second_path=b):
        return vision.extract_semantic_frame_observations(
            a, duration=4, max_frames=3,
            raw_sources={"a": str(a), second_id: str(second_path)},
            source_map={"spans": [
                {"cut_start": 0, "cut_end": 2, "source_id": "a", "source_start": 1, "source_end": 3},
                {"cut_start": 2, "cut_end": 4, "source_id": second_id, "source_start": offset,
                 "source_end": offset + 2, "source_path": "/untrusted.mp4"},
            ]},
            vlm_fn=lambda *_: {"expression": "smiling"}, cache_dir=tmp_path,
        )

    assert observe("b").available
    assert calls == [(a, 1.32), (b, 4.0), (b, 5.68)]
    copied = observe("copy")
    assert copied.cache_hit and len(calls) == 3
    assert copied.observations[1].source_id == "copy"
    assert not observe("copy", offset=5).cache_hit
    assert calls[-1] == (b, 6.68)
    assert not observe("copy", second_path=a).cache_hit
    assert calls[-1] == (a, 5.68)
