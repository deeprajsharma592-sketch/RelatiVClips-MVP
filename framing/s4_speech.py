"""
RelatiV Dynamic Framing: Stage S4 - Speech and Speaker Attribution.
Integrates Silero VAD, mouth activity normalization, audio-video lag search (cross-correlation),
and speaker attribution with hysteresis and minimum holds.
Outputs speech.json to workdir.
"""

from pathlib import Path
from typing import List, Dict, Any, Tuple, Optional
import json
import math
import threading
import numpy as np

try:
    import torch
except ImportError:
    torch = None

from .config import compute_config_hash, get_library_versions

_SILERO_LOCK = threading.Lock()
_SILERO_CACHE: Optional[Tuple[Any, Any]] = None


def estimate_av_offset(
    vad_mask: np.ndarray,
    total_mouth_activity: np.ndarray,
    fps: float,
    max_search_ms: float = 300.0,
) -> float:
    """
    Estimates audio-video offset by cross-correlating VAD mask and total mouth activity.
    Positive lag means video lags behind audio.
    Returns lag in milliseconds.
    """
    max_lag_frames = int(round((max_search_ms / 1000.0) * fps))
    if max_lag_frames <= 0 or len(vad_mask) < 2 * max_lag_frames:
        return 0.0

    # Ensure zero-mean centered signals for Pearson cross-correlation
    vad = vad_mask - np.mean(vad_mask)
    mouth = total_mouth_activity - np.mean(total_mouth_activity)

    vad_norm = np.linalg.norm(vad)
    mouth_norm = np.linalg.norm(mouth)
    if vad_norm < 1e-4 or mouth_norm < 1e-4:
        return 0.0

    lags = np.arange(-max_lag_frames, max_lag_frames + 1)
    corrs = np.zeros(len(lags))

    n = len(vad)
    for idx, lag in enumerate(lags):
        if lag >= 0:
            # mouth is shifted right by lag: mouth[lag:] aligns with vad[:n-lag]
            v = vad[:n - lag] if lag > 0 else vad
            m = mouth[lag:]
        else:
            # lag < 0: vad[-lag:] aligns with mouth[:n+lag]
            v = vad[-lag:]
            m = mouth[:n + lag]

        if len(v) > 0 and len(m) > 0:
            corrs[idx] = np.sum(v * m)

    best_idx = int(np.argmax(corrs))
    best_lag_frames = lags[best_idx]
    best_corr = corrs[best_idx]

    # Check if correlation peak is distinct from baseline
    mean_corr = np.mean(corrs)
    std_corr = np.std(corrs)
    if std_corr > 1e-5 and (best_corr - mean_corr) > 1.2 * std_corr:
        lag_ms = (best_lag_frames / fps) * 1000.0
        return float(round(lag_ms, 2))
    return 0.0


def attribute_speaker(
    track_activities: Dict[str, float],
    vad_active: bool,
    current_speaker: str,
    switch_margin: float = 1.3,
    activity_floor: float = 0.25,
) -> str:
    """
    Attributes active speaker from normalized mouth activities given VAD presence.
    Returns: "P1", "P2", ..., "offscreen", or "unknown"
    """
    if not vad_active:
        return "silence"

    if not track_activities:
        return "offscreen"

    # Find track with highest normalized activity
    sorted_tracks = sorted(track_activities.items(), key=lambda item: item[1], reverse=True)
    best_track, best_act = sorted_tracks[0]

    if best_act < activity_floor:
        return "offscreen"

    # Apply switch margin hysteresis
    if current_speaker in track_activities and current_speaker != best_track:
        curr_act = track_activities[current_speaker]
        if curr_act >= activity_floor and best_act < switch_margin * curr_act:
            return current_speaker

    return best_track


def compute_rolling_activity(mar_series: np.ndarray, window_size: int) -> np.ndarray:
    """Computes rolling standard deviation of MAR over window."""
    n = len(mar_series)
    activity = np.zeros(n, dtype=np.float64)
    half = window_size // 2

    for i in range(n):
        i_start = max(0, i - half)
        i_end = min(n, i + half + 1)
        segment = mar_series[i_start:i_end]
        if len(segment) > 1:
            activity[i] = np.std(segment)
        else:
            activity[i] = 0.0
    return activity


def _silero_jit_available() -> bool:
    """True only when this torch build actually ships ``torch.jit.load``.

    The production CPU image pins ``torch 2.16.0+cpu`` where ``torch.jit`` has
    no ``load``. TorchScript loading and every ``onnx=False`` Silero path raise
    ``AttributeError: module 'torch.jit' has no attribute 'load'`` there.
    """
    jit = getattr(torch, "jit", None) if torch is not None else None
    return callable(getattr(jit, "load", None))


def _hub_silero_vad(onnx: bool):
    """Load Silero VAD from GitHub via ``torch.hub`` and return model + util."""
    model, utils = torch.hub.load(
        repo_or_dir="snakers4/silero-vad",
        model="silero_vad",
        onnx=onnx,
        trust_repo=True,
    )
    return model, utils[0]


def _load_silero_vad():
    """Load and cache Silero VAD, preferring the ONNX runtime build.

    Order matters on the production CPU image: the TorchScript build is
    unusable (``torch.jit.load`` is missing), so ``load_silero_vad(onnx=True)``
    is tried first and the TorchScript variants are only attempted when ONNX is
    unavailable. Every failure is recorded so the caller's RMS fallback can log
    a single actionable reason.
    """
    global _SILERO_CACHE
    with _SILERO_LOCK:
        if _SILERO_CACHE is not None:
            return _SILERO_CACHE

        problems: List[str] = []
        load_silero_vad = None
        get_speech_timestamps = None
        try:
            from silero_vad import get_speech_timestamps as _get_speech_timestamps
            from silero_vad import load_silero_vad as _load_silero_vad

            load_silero_vad = _load_silero_vad
            get_speech_timestamps = _get_speech_timestamps
        except Exception as exc:  # package not installed in this image
            problems.append(f"silero_vad package unavailable ({exc})")

        attempts: List[Tuple[str, Any]] = []
        if load_silero_vad is not None:
            attempts.append(
                ("silero_vad onnx", lambda: (load_silero_vad(onnx=True), get_speech_timestamps))
            )
            # TorchScript build: only worth a try when torch.jit can load it.
            if _silero_jit_available():
                attempts.append(
                    ("silero_vad torchscript", lambda: (load_silero_vad(), get_speech_timestamps))
                )
        if torch is not None:
            attempts.append(("torch.hub onnx", lambda: _hub_silero_vad(onnx=True)))
            if _silero_jit_available():
                attempts.append(("torch.hub torchscript", lambda: _hub_silero_vad(onnx=False)))

        for label, load in attempts:
            try:
                model, timestamps = load()
            except Exception as exc:
                problems.append(f"{label} failed ({type(exc).__name__}: {exc})")
                continue
            if model is None or timestamps is None:
                problems.append(f"{label} returned no usable model")
                continue
            _SILERO_CACHE = (model, timestamps)
            return _SILERO_CACHE

        detail = "; ".join(problems) if problems else "no loader available"
        raise RuntimeError(f"Silero VAD unavailable: {detail}")


def run_silero_vad(
    wav_path: Optional[Path],
    total_frames: int,
    fps: float,
    threshold: float = 0.5,
    min_speech_s: float = 0.25,
    min_silence_s: float = 0.3,
) -> np.ndarray:
    """Runs Silero VAD on audio WAV and returns boolean frame mask."""
    vad_mask = np.zeros(total_frames, dtype=np.float64)
    if wav_path is None or not Path(wav_path).exists():
        return vad_mask

    try:
        import scipy.io.wavfile as wavfile
        sr, audio_data = wavfile.read(str(wav_path))
        if audio_data.ndim > 1:
            audio_data = audio_data.mean(axis=1)

        if audio_data.dtype == np.int16:
            audio_float = audio_data.astype(np.float32) / 32768.0
        elif audio_data.dtype == np.int32:
            audio_float = audio_data.astype(np.float32) / 2147483648.0
        else:
            audio_float = audio_data.astype(np.float32)

        model, get_speech_timestamps = _load_silero_vad()
        # The ONNX wrapper (preferred loader) still expects a torch tensor;
        # numpy is only passed through for exotic runtimes that accept arrays.
        model_input: Any = audio_float
        if torch is not None:
            try:
                model_input = torch.from_numpy(np.ascontiguousarray(audio_float))
            except Exception:
                model_input = audio_float
        min_speech_ms = int(min_speech_s * 1000)
        min_silence_ms = int(min_silence_s * 1000)
        # Silero models keep internal recurrent state and are not safe to run
        # concurrently from parallel clip threads; concurrent calls segfault.
        # ONNX sessions are no better once the wrapper mutates shared state.
        with _SILERO_LOCK:
            speech_timestamps = get_speech_timestamps(
                model_input,
                model,
                sampling_rate=sr,
                threshold=threshold,
                min_speech_duration_ms=min_speech_ms,
                min_silence_duration_ms=min_silence_ms,
            )
        for ts in speech_timestamps:
            start_s = ts["start"] / float(sr)
            end_s = ts["end"] / float(sr)
            f_start = max(0, int(round(start_s * fps)))
            f_end = min(total_frames, int(round(end_s * fps)))
            vad_mask[f_start:f_end] = 1.0
        return vad_mask
    except Exception as e:
        print(f"[Warning] Silero VAD failed, using RMS energy fallback: {e}")

    # RMS energy VAD fallback when torch/silero_vad is unavailable
    try:
        import scipy.io.wavfile as wavfile
        sr, audio_data = wavfile.read(str(wav_path))
        if audio_data.ndim > 1:
            audio_data = audio_data.mean(axis=1)
        audio_float = audio_data.astype(np.float32) / (32768.0 if audio_data.dtype == np.int16 else 1.0)
        hop = max(1, int(sr / max(1.0, fps)))
        frame_rms = np.array([
            float(np.sqrt(np.mean(audio_float[i * hop : (i + 1) * hop] ** 2)))
            for i in range(min(total_frames, len(audio_float) // hop))
        ])
        if len(frame_rms) > 0:
            thresh = max(0.01, float(np.percentile(frame_rms, 25)) + 0.15 * float(np.percentile(frame_rms, 95)))
            vad_mask[: len(frame_rms)] = (frame_rms > thresh).astype(np.float64)
    except Exception:
        pass

    return vad_mask


def _detection_runs(samples):
    """A bridge has no measured mouth signal. Never interpolate across it."""
    run = []
    for sample in samples:
        if sample.get("bridge") or sample.get("score", 1) <= 0:
            if run:
                yield run
                run = []
        else:
            run.append(sample)
    if run:
        yield run


def attribute_speech_pipeline(
    wav_path: Optional[Path],
    tracks_data: List[Dict[str, Any]],
    total_frames: int,
    fps: float,
    workdir: Path,
    config: Dict[str, Any],
    speaker_turns=(),
) -> Dict[str, Any]:
    """
    Full S4 pipeline executing VAD, mouth activity normalization, lag compensation,
    and frame-by-frame speaker attribution.
    """
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)

    spk_cfg = config.get("speaker", {})
    vad_threshold = float(spk_cfg.get("vad_threshold", 0.5))
    min_speech_s = float(spk_cfg.get("min_speech_s", 0.25))
    min_silence_s = float(spk_cfg.get("min_silence_s", 0.3))
    mouth_window_s = float(spk_cfg.get("mouth_window_s", 0.4))
    switch_margin = float(spk_cfg.get("switch_margin", 1.3))
    unknown_hold_s = float(spk_cfg.get("unknown_hold_s", 1.5))
    av_offset_search_ms = float(spk_cfg.get("av_offset_search_ms", 300.0))
    activity_floor = float(spk_cfg.get("activity_floor", 0.25))

    # 1. Silero VAD
    vad_mask = run_silero_vad(
        wav_path=wav_path,
        total_frames=total_frames,
        fps=fps,
        threshold=vad_threshold,
        min_speech_s=min_speech_s,
        min_silence_s=min_silence_s,
    )

    # 2. Extract and interpolate MAR per track
    window_frames = max(3, int(round(mouth_window_s * fps)))
    track_normalized_acts: Dict[str, np.ndarray] = {}
    total_mouth = np.zeros(total_frames, dtype=np.float64)

    # Panel names are local to a shot and can be reused by unrelated faces.
    # Keep continuous detection runs distinct for lag, holds and diarization.
    runs = []
    for trk in tracks_data:
        label = trk.get("panel_label") or f"P{trk.get('track_id', 0) + 1}"
        for samples in _detection_runs(trk.get("samples", [])):
            times = np.array([s["t"] * fps for s in samples])
            # S3 rounds timestamps to four decimals. Recover frame boundaries.
            first = max(0, math.ceil(times[0] - fps * 0.00005))
            stop = min(total_frames, math.floor(times[-1] + fps * 0.00005) + 1)
            if stop <= first:
                continue
            values = [s["mar"] for s in samples]
            # YuNet motion compares consecutive images. The initial zero is
            # synthetic and the first difference after a gap is unreliable.
            if "mouth" in samples[0]:
                values[0] = values[1] if len(values) > 1 else 0.0
            raw = np.interp(np.arange(first, stop), times, values)
            activity = compute_rolling_activity(raw, window_frames)
            noise_floor = 0.003
            speaking = activity[activity >= noise_floor]
            baseline = max(0.015, float(np.median(speaking))) if speaking.size else 0.02
            normalized = np.where(activity >= noise_floor, activity / baseline, 0.0)
            total_mouth[first:stop] += activity
            runs.append((trk, label, first, stop, normalized))

    # 3. Audio/Video Offset Estimation
    detected_lag_ms = estimate_av_offset(
        vad_mask=vad_mask,
        total_mouth_activity=total_mouth,
        fps=fps,
        max_search_ms=av_offset_search_ms,
    )
    lag_frames = int(round((detected_lag_ms / 1000.0) * fps))

    visible_runs = []
    boundaries = set()
    for trk, label, first, stop, normalized in runs:
        # Only align frames inside the same run, even when adjacent shots
        # reuse P1. Missing evidence remains zero at the exposed edge.
        a, b = max(first, first - lag_frames), min(stop, stop - lag_frames)
        if b <= a:
            continue
        if label not in track_normalized_acts:
            track_normalized_acts[label] = np.zeros(total_frames)
        dest = track_normalized_acts[label][a:b]
        source = normalized[a + lag_frames - first:b + lag_frames - first]
        np.maximum(dest, source, out=dest)
        boundaries.update(((a, label), (b, label)))
        visible_runs.append({"panel_label": label, "shot_id": trk.get("shot_id", 0),
                             "start_s": a / fps, "end_s": (b - 1) / fps})

    # 4. Attribution frame by frame
    frame_labels = []
    current_speaker = "unknown"
    last_known_speaker = "unknown"
    unknown_frames_count = 0
    unknown_hold_frames = int(round(unknown_hold_s * fps))
    min_hold_frames = int(round(0.4 * fps))
    hold_counter = 0

    for f in range(total_frames):
        vad_on = bool(vad_mask[f] > 0.5)

        acts = {
            label: float(track_normalized_acts[label][f])
            for label in track_normalized_acts
        }

        if (f, current_speaker) in boundaries:
            current_speaker = "unknown"
            hold_counter = 0

        if not vad_on:
            # When audio is silent, frame is silence
            final_spk = "silence"
            conf = 0.9
            hold_counter = 0
            unknown_frames_count = 0
        else:
            candidate = attribute_speaker(
                track_activities=acts,
                vad_active=True,
                current_speaker=current_speaker,
                switch_margin=switch_margin,
                activity_floor=activity_floor,
            )

            # Minimum hold of 0.4s after a speaker switch
            if hold_counter > 0 and current_speaker in acts:
                hold_counter -= 1
                spk_to_assign = current_speaker
            else:
                if candidate != current_speaker:
                    current_speaker = candidate
                    hold_counter = min_hold_frames
                spk_to_assign = current_speaker

            # Rule 6: unknown is held at the previous speaker for up to unknown_hold_s
            if spk_to_assign == "unknown":
                unknown_frames_count += 1
                if unknown_frames_count <= unknown_hold_frames and last_known_speaker not in ["unknown", "silence"]:
                    final_spk = last_known_speaker
                else:
                    final_spk = "unknown"
            else:
                unknown_frames_count = 0
                last_known_speaker = spk_to_assign
                final_spk = spk_to_assign

            # Confidence metric
            if final_spk in acts:
                conf = min(1.0, max(0.5, acts[final_spk] / 2.0))
            elif final_spk == "offscreen":
                conf = 0.8
            else:
                conf = 0.5

        frame_labels.append({
            "frame_idx": f,
            "t": round(f / fps, 4),
            "speaker": final_spk,
            "confidence": round(conf, 3),
        })

    from .diarization import apply_turns
    matched = apply_turns(frame_labels, visible_runs, speaker_turns, track_normalized_acts,
                          fps, 0, activity_floor, switch_margin)

    # Compress into intervals
    intervals = []
    if frame_labels:
        curr_int = {
            "speaker": frame_labels[0]["speaker"],
            "start_s": frame_labels[0]["t"],
            "end_s": frame_labels[0]["t"],
            "confidence": frame_labels[0]["confidence"],
        }
        for item in frame_labels[1:]:
            if item["speaker"] == curr_int["speaker"]:
                curr_int["end_s"] = item["t"]
                curr_int["confidence"] = round((curr_int["confidence"] + item["confidence"]) / 2.0, 3)
            else:
                intervals.append(curr_int)
                curr_int = {
                    "speaker": item["speaker"],
                    "start_s": item["t"],
                    "end_s": item["t"],
                    "confidence": item["confidence"],
                }
        intervals.append(curr_int)

    output_payload = {
        "_meta": {
            "config_hash": compute_config_hash(config),
            "versions": get_library_versions(),
        },
        "av_offset_ms": detected_lag_ms,
        "diarized_frames": matched,
        "intervals": intervals,
        "frames": frame_labels,
    }

    speech_file = workdir / "speech.json"
    with open(speech_file, "w", encoding="utf-8") as f:
        json.dump(output_payload, f, indent=2)

    return output_payload
