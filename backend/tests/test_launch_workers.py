import subprocess
from pathlib import Path

from backend import overflow
from backend.segmentation.recovery import transcript_reserves


def test_loq_free_serializes_native_clip_work(tmp_path):
    script = Path("scripts/start_free_worker.sh").read_text().split("if command -v flock")[0]
    subprocess.run(["bash", "-c", script + """
test "$PIPELINE_CLIP_PARALLELISM" = 1
test "$PIPELINE_PROGRESSIVE_CLIPS" = 1
"""], env={"RELATIV_ROOT": str(tmp_path), "PIPELINE_CLIP_PARALLELISM": "3"}, check=True)


def test_native_child_crash_is_retryable():
    from backend.worker import child_retry

    assert child_retry(-11) and child_retry(-6)
    assert not child_retry(1) and not child_retry(0) and not child_retry(None)


def test_overflow_immediate_and_isolated(monkeypatch):
    monkeypatch.delenv("OVERFLOW_PREMIUM_DELAY_SECONDS", raising=False)
    assert overflow.premium_delay() == 60
    for value in ("0", "-1"):
        monkeypatch.setenv("OVERFLOW_PREMIUM_DELAY_SECONDS", value)
        assert overflow.premium_delay() == 0
    monkeypatch.setenv("RUNPOD_API_KEY", "test")
    assert not overflow.child_env("free")["RUNPOD_API_KEY"]
    assert overflow.child_env("premium")["PIPELINE_CLIP_PARALLELISM"] == "1"


def test_transcript_reserves_keep_indices_without_fake_scores():
    candidates = [{"start": 0, "end": 12, "snippet": " "},
                  {"start": 12, "end": 44, "snippet": "A complete sentence.", "score": 1}]
    assert transcript_reserves(candidates) == [
        dict(moment_index=2, start=12, end=44, chosen=False, best_effort=True,
             snapped_text="A complete sentence.")]


def test_full_transcript_separates_changed_audio_and_pool(tmp_path):
    from backend.pipeline.cache import audio_transcript_path
    path = tmp_path / "audio.wav"
    assert audio_transcript_path("url", path, "free") is None
    path.write_bytes(b"first")
    key = audio_transcript_path("url", path, "free")
    assert key != audio_transcript_path("url", path, "premium")
    path.write_bytes(b"second")
    assert key != audio_transcript_path("url", path, "free")
