"""Silero VAD loading + thread-safety checks.

Production runs ``torch 2.16.0+cpu`` where ``hasattr(torch.jit, "load")`` is
False, so every TorchScript Silero path raises ``AttributeError`` and only
``load_silero_vad(onnx=True)`` works. These tests pin the ONNX-first order and
the serialized inference contract.
"""
import sys
import threading
import time
import types
import wave
from types import SimpleNamespace

import numpy as np

from framing import s4_speech


def _write_silence(tmp_path):
    wav_path = tmp_path / "audio.wav"
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\x00\x00" * 16000)
    return wav_path


def _fake_silero_module(load_impl):
    module = types.ModuleType("silero_vad")
    module.load_silero_vad = load_impl
    module.get_speech_timestamps = lambda *args, **kwargs: []
    return module


def test_silero_prefers_onnx_when_torchscript_is_unavailable(monkeypatch):
    """With no ``torch.jit.load``, ``onnx=False`` must never be attempted."""
    calls = []

    def load_silero_vad(onnx=False):
        calls.append(bool(onnx))
        if not onnx:
            raise AttributeError("module 'torch.jit' has no attribute 'load'")
        return "onnx-model"

    torch_stub = SimpleNamespace(
        from_numpy=lambda data: data,
        jit=SimpleNamespace(),  # production image: no ``load`` attribute
    )
    module = _fake_silero_module(load_silero_vad)
    monkeypatch.setattr(s4_speech, "torch", torch_stub)
    monkeypatch.setitem(sys.modules, "silero_vad", module)
    monkeypatch.setattr(s4_speech, "_SILERO_CACHE", None)

    model, timestamps = s4_speech._load_silero_vad()
    assert model == "onnx-model"
    assert timestamps is module.get_speech_timestamps
    assert calls == [True]

    # The model is cached per process; a second clip never reloads it.
    assert s4_speech._load_silero_vad()[0] == "onnx-model"
    assert calls == [True]


def test_silero_falls_back_to_torchscript_only_when_onnx_fails(monkeypatch):
    calls = []

    def load_silero_vad(onnx=False):
        calls.append(bool(onnx))
        if onnx:
            raise RuntimeError("onnxruntime is not installed")
        return "jit-model"

    torch_stub = SimpleNamespace(
        from_numpy=lambda data: data,
        jit=SimpleNamespace(load=lambda *_args, **_kwargs: None),
    )
    monkeypatch.setattr(s4_speech, "torch", torch_stub)
    monkeypatch.setitem(sys.modules, "silero_vad", _fake_silero_module(load_silero_vad))
    monkeypatch.setattr(s4_speech, "_SILERO_CACHE", None)

    model, _timestamps = s4_speech._load_silero_vad()
    assert model == "jit-model"
    assert calls == [True, False]


def test_silero_hub_never_requests_torchscript_without_jit_load(monkeypatch):
    """``torch.hub`` onnx=False must be skipped when torch.jit cannot load."""
    hub_calls = []

    def hub_load(**kwargs):
        hub_calls.append(bool(kwargs["onnx"]))
        return f"hub-{kwargs['onnx']}", [object()]

    torch_stub = SimpleNamespace(
        from_numpy=lambda data: data,
        jit=SimpleNamespace(),  # missing load
        hub=SimpleNamespace(load=hub_load),
    )
    monkeypatch.setattr(s4_speech, "torch", torch_stub)
    # ``None`` in sys.modules makes ``from silero_vad import ...`` raise.
    monkeypatch.setitem(sys.modules, "silero_vad", None)
    monkeypatch.setattr(s4_speech, "_SILERO_CACHE", None)

    model, _timestamps = s4_speech._load_silero_vad()
    assert model == "hub-True"
    assert hub_calls == [True]


def test_silero_load_reports_every_failure_reason(monkeypatch):
    def load_silero_vad(onnx=False):
        raise RuntimeError(f"onnx={onnx} unavailable")

    torch_stub = SimpleNamespace(
        from_numpy=lambda data: data,
        jit=SimpleNamespace(load=lambda *_a, **_k: None),
        hub=SimpleNamespace(load=lambda **_kwargs: (_ for _ in ()).throw(RuntimeError("no hub"))),
    )
    monkeypatch.setattr(s4_speech, "torch", torch_stub)
    monkeypatch.setitem(sys.modules, "silero_vad", _fake_silero_module(load_silero_vad))
    monkeypatch.setattr(s4_speech, "_SILERO_CACHE", None)

    try:
        s4_speech._load_silero_vad()
    except RuntimeError as exc:
        message = str(exc)
    else:  # pragma: no cover - the loader must fail here
        raise AssertionError("expected RuntimeError")
    assert "onnx=True unavailable" in message
    assert "onnx=False unavailable" in message


def test_silero_inference_serialized_across_threads(monkeypatch, tmp_path):
    wav_path = _write_silence(tmp_path)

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


def test_silero_onnx_model_runs_without_torch_and_fills_mask(monkeypatch, tmp_path):
    """An OnnxWrapper-style model must not require ``torch.from_numpy``."""
    wav_path = _write_silence(tmp_path)
    seen = {}

    class _OnnxWrapper:
        pass

    def fake_timestamps(wav, model, **kwargs):
        seen["input"] = wav
        seen["model"] = model
        seen["sampling_rate"] = kwargs["sampling_rate"]
        return [{"start": 0, "end": 16000}]

    monkeypatch.setattr(s4_speech, "torch", None)
    monkeypatch.setattr(s4_speech, "_load_silero_vad", lambda: (_OnnxWrapper(), fake_timestamps))

    mask = s4_speech.run_silero_vad(wav_path, total_frames=30, fps=30.0)

    assert mask[0] == 1.0 and mask[29] == 1.0
    assert isinstance(seen["model"], _OnnxWrapper)
    assert isinstance(seen["input"], np.ndarray)
    assert seen["sampling_rate"] == 16000


def test_silero_failure_falls_back_to_rms_energy(monkeypatch, tmp_path):
    wav_path = _write_silence(tmp_path)

    def _boom():
        raise RuntimeError("Silero VAD unavailable: every loader failed")

    monkeypatch.setattr(s4_speech, "torch", None)
    monkeypatch.setattr(s4_speech, "_load_silero_vad", _boom)

    mask = s4_speech.run_silero_vad(wav_path, total_frames=30, fps=30.0)

    # Silence: the RMS fallback returns a mask of the right shape, all off.
    assert mask.shape == (30,)
    assert float(mask.sum()) == 0.0
