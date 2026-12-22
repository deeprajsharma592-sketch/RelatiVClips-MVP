import threading
import time
import wave
from types import SimpleNamespace

from framing import s4_speech


def test_silero_inference_serialized_across_threads(monkeypatch, tmp_path):
    wav_path = tmp_path / "audio.wav"
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\x00\x00" * 16000)

    active = 0
    max_active = 0
    guard = threading.Lock()

    def fake_timestamps(wav, model, **kwargs):
        nonlocal active, max_active
        with guard:
            active += 1
            max_active = max(max_active, active)
        time.sleep(0.05)
        with guard:
            active -= 1
        return [{"start": 0, "end": 16000}]

    monkeypatch.setattr(s4_speech, "torch", SimpleNamespace(from_numpy=lambda data: data))
    monkeypatch.setattr(s4_speech, "_load_silero_vad", lambda: (object(), fake_timestamps))
    monkeypatch.setattr(s4_speech, "_SILERO_LOCK", threading.Lock())

    results = []
    errors = []

    def worker():
        try:
            results.append(s4_speech.run_silero_vad(wav_path, total_frames=30, fps=30.0))
        except BaseException as exc:  # pragma: no cover - surfaced below
            errors.append(repr(exc))

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=5)

    assert not errors
    assert len(results) == 2
    assert max_active == 1
