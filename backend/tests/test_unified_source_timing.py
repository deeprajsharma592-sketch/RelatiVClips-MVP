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


def test_validate_word_timestamps_rejects_synthetic_and_reversed_timings():
    # Genuine human speech varies in word duration and inter-word gaps -> passes with QA stats
    real_words = [
        {"word": "Paper", "start": 0.12, "end": 0.41},
        {"word": "Boat", "start": 0.43, "end": 0.72},
        {"word": "Zero", "start": 0.75, "end": 1.18},
        {"word": "has", "start": 1.25, "end": 1.38},
        {"word": "75", "start": 1.40, "end": 1.84},
        {"word": "mg", "start": 1.85, "end": 2.31},
    ]
    qa = tx.validate_word_timestamps(real_words, duration_s=2.5)
    assert qa["ordering_ok"] is True
    assert qa["synthetic_detected"] is False
    assert qa["word_count"] == 6
    assert qa["median_word_dur_ms"] > 100

    # Synthetic evenly-spaced words (every word 0.30s, every gap 0.00s) -> rejected!
    synthetic = [
        {"word": f"w{i}", "start": round(i * 0.30, 3), "end": round((i + 1) * 0.30, 3)}
        for i in range(8)
    ]
    with pytest.raises(tx.TranscriptionUnavailableError, match="synthetic"):
        tx.validate_word_timestamps(synthetic, duration_s=2.4)

    # Non-monotonic timestamps -> rejected!
    reversed_words = [
        {"word": "one", "start": 1.0, "end": 1.4},
        {"word": "two", "start": 0.5, "end": 0.9},
    ]
    with pytest.raises(tx.TranscriptionUnavailableError, match="Non-monotonic"):
        tx.validate_word_timestamps(reversed_words)


def test_transcription_cache_keys_by_config_and_invalidates_on_model_change(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIFIED_TRANSCRIPT_CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(tx.importlib.util, "find_spec", lambda name: None)
    monkeypatch.setattr(tx, "_extract_wav_16k", lambda *_: None)
    model_name = {"name": "ggml-small.bin"}
    monkeypatch.setattr(tx, "_find_whisper_cpp", lambda: (Path("cli"), Path(model_name["name"])))

    entries = [
        {"text": " Paper", "offsets": {"from": 100, "to": 380}},
        {"text": " Boat", "offsets": {"from": 410, "to": 820}},
    ]
    run_count = {"n": 0}

    def run(args, **kwargs):
        run_count["n"] += 1
        Path(args[args.index("-of") + 1] + ".json").write_text(json.dumps({"transcription": entries}))

    monkeypatch.setattr(tx.subprocess, "run", run)
    r1 = tx.transcribe_media_cached("clip.mp4", sha256="abc123")
    r2 = tx.transcribe_media_cached("clip.mp4", sha256="abc123")
    assert r1["cache_hit"] is False and r2["cache_hit"] is True and run_count["n"] == 1
    assert r1["timing_qa"]["word_count"] == 2

    # Switching whisper model invalidates old cache key automatically
    model_name["name"] = "ggml-large-v3-turbo-q5_0.bin"
    r3 = tx.transcribe_media_cached("clip.mp4", sha256="abc123")
    assert r3["cache_hit"] is False and run_count["n"] == 2


def test_selective_vlm_invalidation_and_refresh_on_take_restore(tmp_path, monkeypatch):
    take_a = tmp_path / "take_a.mp4"
    take_b = tmp_path / "take_b.mp4"
    take_c = tmp_path / "take_c.mp4"
    take_a.write_bytes(b"take-a-blue-mug")
    take_b.write_bytes(b"take-b-red-can")
    take_c.write_bytes(b"take-c-outro")

    sampled: list[tuple[Path, float]] = []

    def fake_extract(path, t):
        sampled.append((path, t))
        return path.read_bytes()

    monkeypatch.setattr(vision, "_extract_jpeg_frame", fake_extract)

    def fake_vlm(jpeg_bytes, _t, _hint):
        if b"red-can" in jpeg_bytes:
            return {"visible_product": "red coffee can", "expression": "smiling", "confidence": 0.92}
        return {"visible_product": "blue mug", "expression": "neutral", "confidence": 0.85}

    existing = {
        "available": True,
        "status": "injected_vlm",
        "model": "qwen3-vl:4b",
        "observations": [
            {"t_cut": 0.5, "source_id": "take_a", "source_t": 0.5, "visible_product": "blue mug", "gestures": [], "expression": "neutral"},
            {"t_cut": 3.0, "source_id": "take_a", "source_t": 3.0, "visible_product": "blue mug", "gestures": [], "expression": "neutral"},
            {"t_cut": 6.5, "source_id": "take_c", "source_t": 1.5, "visible_product": None, "gestures": ["wave"], "expression": "smiling"},
        ],
    }

    # Replace span [2.0..5.0] (dur=3.0) with a longer take_b span [2.0..6.0] (dur=4.0, delta=+1.0s)
    updated = vision.invalidate_and_refresh_span_observations(
        existing,
        affected_cut_start=2.0,
        affected_cut_end=5.0,
        new_cut_start=2.0,
        new_cut_end=6.0,
        new_source_id="take_b",
        new_source_start=10.0,
        new_source_end=14.0,
        raw_sources={"take_a": str(take_a), "take_b": str(take_b), "take_c": str(take_c)},
        cache_dir=tmp_path,
        vlm_fn=fake_vlm,
    )
    assert updated["invalidated_count"] == 1
    assert updated["refreshed_count"] == 1
    # Only take_b was re-sampled at its trimmed source time (~12.0s), NOT take_a or take_c!
    assert len(sampled) == 1
    assert sampled[0][0] == take_b
    assert 10.0 <= sampled[0][1] <= 14.0

    obs = updated["observations"]
    assert len(obs) == 3
    assert obs[0]["t_cut"] == 0.5 and obs[0]["visible_product"] == "blue mug"  # preserved untouched
    assert obs[1]["source_id"] == "take_b" and obs[1]["visible_product"] == "red coffee can"  # refreshed!
    assert obs[2]["t_cut"] == 7.5 and obs[2]["source_id"] == "take_c"  # shifted by +1.0s delta!


def test_selective_vlm_skips_redundant_frames_and_records_ollama_telemetry(tmp_path, monkeypatch):
    import io
    from PIL import Image

    vid = tmp_path / "static_clip.mp4"
    vid.write_bytes(b"fake-video")

    def make_jpeg(rgb):
        buf = io.BytesIO()
        Image.new("RGB", (64, 64), rgb).save(buf, format="JPEG")
        return buf.getvalue()

    frames_by_idx = [make_jpeg((20, 40, 80)), make_jpeg((20, 40, 80)), make_jpeg((220, 180, 40))]
    call_i = {"n": 0}

    def fake_extract(_path, _t):
        i = min(call_i["n"], len(frames_by_idx) - 1)
        call_i["n"] += 1
        return frames_by_idx[i]

    monkeypatch.setattr(vision, "_extract_jpeg_frame", fake_extract)

    observed_calls = []

    class FakeResp:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def read(self):
            return json.dumps({
                "load_duration": 150_000_000,
                "prompt_eval_duration": 400_000_000,
                "eval_duration": 900_000_000,
                "total_duration": 1_450_000_000,
                "prompt_eval_count": 120,
                "eval_count": 48,
                "response": '{"expression":"smiling","confidence":0.9,"protected_moment_candidate":true,"visible_product":null,"gestures":[],"demonstration_active":false,"framing_note":"mid"}',
            }).encode("utf-8")

    def fake_urlopen(req, timeout=0):
        body = json.loads(req.data.decode("utf-8"))
        observed_calls.append(body)
        return FakeResp()

    monkeypatch.setattr(vision.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setenv("RELATIV_GPU_LOCK_FILE", str(tmp_path / "gpu.lock"))

    summary = vision.extract_semantic_frame_observations(
        vid,
        duration=10.0,
        max_frames=3,
        ollama_host="http://127.0.0.1:11434",
        cache_dir=tmp_path,
    )
    assert summary.available is True
    # Middle frame was identical to opening frame -> selectively skipped!
    assert len(observed_calls) == 2
    assert summary.perf_telemetry["frames_skipped_redundant"] == 1
    assert summary.perf_telemetry["load_ms_total"] == 300.0
    assert summary.perf_telemetry["eval_ms_total"] == 1800.0
    # Verify raw generation, keep_alive, and bounded num_predict are sent to Ollama
    assert observed_calls[0]["raw"] is True
    assert observed_calls[0]["keep_alive"] == "10m"
    assert observed_calls[0]["options"]["num_predict"] <= 512


def test_incomplete_thinking_never_cached(monkeypatch, tmp_path):
    import io
    import json
    from backend.pipeline.unified_edit import semantic_vision as vision

    src = tmp_path / "raw"
    src.write_bytes(b"video")
    monkeypatch.setattr(vision, "_extract_jpeg_frame", lambda *_: b"frame")
    budgets = []
    replies = iter(["", "{}", "garbage", '{"expression":"focused","confidence":0.8,"protected_moment_candidate":false,"visible_product":null,"gestures":[],"demonstration_active":false,"framing_note":"mid"}'])

    def respond(req, timeout):
        body = json.loads(req.data)
        budgets.append(body["options"]["num_predict"])
        assert body["format"]["type"] == "object"
        return io.BytesIO(json.dumps({"thinking": "{}", "response": next(replies)}).encode())

    monkeypatch.setattr(vision.urllib.request, "urlopen", respond)
    def run():
        return vision.extract_semantic_frame_observations(src, duration=2, max_frames=1, cache_dir=tmp_path)
    assert not run().available
    assert run().available
    assert run().cache_hit
    assert budgets == [220, 1536, 220, 1536]


def test_product_identity_requires_contact_and_label_evidence():
    from backend.pipeline.unified_edit.semantic_vision import _qualify_product

    def evaluate(category, interaction, score, label):
        answer = dict(visible_product=category, interaction=interaction, confidence=score,
                      label_text=label, gestures=["pointing"])
        _qualify_product(answer)
        assert answer["gestures"] == ["pointing"]
        assert "label_text" not in answer
        return answer

    assert evaluate("box", "none", .99, "BRAND")["visible_product"] is None
    ambiguous = evaluate("device", "using", .42, "unknown")
    assert ambiguous["visible_product"] is None and ambiguous["protected_moment_candidate"]
    partial = evaluate("tube", "holding", .75, "SUNSCREEN")
    assert partial["visible_product"] == "tube" and "important_action" not in partial
    supported = evaluate("book", "holding", .95, "FIELD NOTES")
    assert "FIELD NOTES" in supported["important_action"]
    assert "Unverified" in supported["uncertainty_note"]


def test_product_conflict_is_local_to_take_and_retains_gestures(monkeypatch):
    from backend.pipeline.unified_edit import semantic_vision as v
    import io
    import json

    def respond(req, timeout):
        obj = dict(visible_product="box", interaction="holding", label_text="UNRELATED LABEL",
                   expression="neutral", gestures=["raising"], demonstration_active=True,
                   protected_moment_candidate=True, framing_note="UNRELATED LABEL", confidence=.96)
        return io.BytesIO(json.dumps({"response": json.dumps(obj)}).encode())

    monkeypatch.setattr(v.urllib.request, "urlopen", respond)
    observe = v._default_ollama_frame_observer(product_mode=True)
    raw = observe(b"jpeg", 0, "this is a demo")
    assert "UNRELATED" not in str(raw)
    assert "UNRELATED LABEL" in observe(b"jpeg", 0, "unrelated label here")["important_action"]
    frames = [v._parse_observation(dict(raw, visible_product=category), t, sid, t)
              for t, (sid, category) in enumerate([("a", "box"), ("a", "box"), ("a", "jar"), ("b", "jar")])]
    checked = v._check_product_evidence(frames)
    assert [o.visible_product for o in checked] == ["box", "box", None, "jar"]
    assert checked[2].protected_moment_candidate and checked[2].gestures == ("raising",)
    assert "Conflicting" in checked[2].uncertainty_note
