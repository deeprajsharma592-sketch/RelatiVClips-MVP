"""Cached LOQ-first / local-first word-level transcription & Phase 2.5 cut builder for Unified Edit.

Strict policy:
  - Content-SHA256 disk cache FIRST (zero repeat GPU/CPU transcription on re-edits).
  - Local `faster-whisper` (LOQ RTX 5050 / CPU) primary when installed.
  - Local `whisper-cli` (whisper.cpp Metal/CPU) fallback when binary + model exist locally.
  - NEVER silently invoke paid RunPod transcription.
  - NEVER silently fabricate evenly-spaced guessed word timestamps as a default.
  - Preserves rejected alternate takes WITH their real word-level timestamps so
    `restore_alternate_take` realigns captions, words, cuts, and export audio cleanly.
"""
from __future__ import annotations

from dataclasses import asdict
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from ..pipeline.narrative_cut import (
    CutSpan,
    SourceCutMap,
    TakeInput,
    WordToken,
    analyze_audio_cues,
    analyze_visual_cues,
    assemble_narrative_cut,
    load_whisper_words,
    plan_single_take_cut,
    probe_media_geometry,
    score_and_select_multi_takes,
)
from ..pipeline.unified_edit.cost_ledger import ExportCostLedger
from ..utils.config import TEMP_DIR

_TRANSCRIBE_LOCK = threading.Lock()


class TranscriptionUnavailableError(RuntimeError):
    """Raised when no local/LOQ word-level transcriber is available (never falls back to guessed timings)."""


def _cache_dir() -> Path:
    override = os.getenv("UNIFIED_TRANSCRIPT_CACHE_DIR", "").strip()
    d = Path(override).resolve() if override else (TEMP_DIR / "unified_transcript_cache").resolve()
    d.mkdir(parents=True, exist_ok=True)
    return d


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _find_whisper_cpp() -> Tuple[Optional[Path], Optional[Path]]:
    bin_env = os.getenv("WHISPER_CPP_BIN", "").strip()
    candidates = [
        Path(bin_env) if bin_env else None,
        Path(shutil.which("whisper-cli")) if shutil.which("whisper-cli") else None,
        Path.home() / ".cache/wingman/whisper.cpp/build/bin/whisper-cli",
    ]
    binary = next((p for p in candidates if p is not None and p.is_file() and os.access(p, os.X_OK)), None)
    if binary is None:
        return None, None

    model_env = os.getenv("WHISPER_CPP_MODEL", "").strip()
    model_candidates = [
        Path(model_env) if model_env else None,
        Path.home() / ".cache/wingman/ggml-large-v3-turbo-q5_0.bin",
        Path.home() / ".cache/wingman/ggml-small.bin",
        Path.home() / ".cache/wingman/ggml-base.bin",
    ]
    model = next((p for p in model_candidates if p is not None and p.is_file()), None)
    return binary, model


def local_transcription_capabilities() -> Dict[str, Any]:
    has_fw = bool(importlib.util.find_spec("faster_whisper"))
    wbin, wmod = _find_whisper_cpp()
    return {
        "available": has_fw or (wbin is not None and wmod is not None),
        "faster_whisper": has_fw,
        "whisper_cpp": bool(wbin and wmod),
        "whisper_cpp_model": wmod.name if wmod else None,
    }


def _extract_wav_16k(video_path: Path, wav_path: Path) -> None:
    ffmpeg = os.getenv("FFMPEG_PATH", "").strip() or shutil.which("ffmpeg") or "ffmpeg"
    subprocess.run(
        [
            ffmpeg, "-nostdin", "-v", "error", "-y",
            "-i", str(video_path),
            "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le",
            str(wav_path),
        ],
        check=True,
        timeout=120,
    )


def _run_whisper_cpp(video_path: Path, binary: Path, model: Path) -> Dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="relativ_wcpp_") as td:
        wav = Path(td) / "audio.wav"
        _extract_wav_16k(video_path, wav)
        out_prefix = Path(td) / "out"
        subprocess.run(
            [
                str(binary),
                "-m", str(model),
                "-f", str(wav),
                # Full JSON alone still groups many words into each segment.
                # Request one word per offset pair before reading segment times.
                "-ml", "1", "-sow", "-ojf",
                "-of", str(out_prefix),
                "-l", "auto",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=240,
        )
        json_out = Path(f"{out_prefix}.json")
        if not json_out.is_file():
            raise TranscriptionUnavailableError("whisper-cli produced no JSON output")
        raw = json.loads(json_out.read_text(encoding="utf-8"))
        for entry in raw.get("transcription", []):
            text = str(entry.get("text", "")).strip()
            offsets = entry.get("offsets") or {}
            if text and (len(text.split()) > 1 or not {"from", "to"} <= offsets.keys()):
                raise TranscriptionUnavailableError("whisper-cli did not return timed words")
        words = load_whisper_words(raw, source_id=video_path.stem)
        dur = float(words[-1].end) if words else 0.0
        return {
            "provider": "local_whisper_cpp",
            "model": model.name,
            "language": str((raw.get("result") or {}).get("language") or "en"),
            "duration_s": round(dur, 3),
            "text": " ".join(w.word for w in words),
            "segments": [
                {
                    "start": 0.0,
                    "end": round(dur, 3),
                    "text": " ".join(w.word for w in words),
                    "words": [{"word": w.word, "start": w.start, "end": w.end} for w in words],
                }
            ],
        }


def _run_local_faster_whisper(video_path: Path) -> Dict[str, Any]:
    from ..pipeline import transcription as local_tx

    with tempfile.TemporaryDirectory(prefix="relativ_fw_") as td:
        wav = Path(td) / "audio.wav"
        _extract_wav_16k(video_path, wav)
        res = local_tx.transcribe_audio(str(wav), task_id=f"ue_{video_path.stem[:12]}")
        if any(seg.get("text", "").strip() and not seg.get("words") for seg in res["segments"]):
            raise TranscriptionUnavailableError("faster-whisper did not return timed words")
        words = load_whisper_words(res, source_id=video_path.stem)
        dur = float(res.get("duration") or (words[-1].end if words else 0.0))
        return {
            "provider": "local_faster_whisper",
            "model": str(res.get("model") or "faster-whisper"),
            "language": str(res.get("language") or "en"),
            "duration_s": round(dur, 3),
            "text": " ".join(w.word for w in words),
            "segments": [
                {
                    "start": 0.0,
                    "end": round(dur, 3),
                    "text": " ".join(w.word for w in words),
                    "words": [{"word": w.word, "start": w.start, "end": w.end} for w in words],
                }
            ],
        }


def _transcription_config_tag(transcriber_fn: Optional[Callable[[Path], Dict[str, Any]]] = None) -> str:
    """Stable hash of active transcription backend, model, and VAD/language settings."""
    if transcriber_fn is not None:
        cfg = {"backend": "injected"}
    elif importlib.util.find_spec("faster_whisper"):
        cfg = {
            "backend": "faster_whisper",
            "model": os.getenv("WHISPER_MODEL", "base.en").strip(),
            "vad": os.getenv("WHISPER_VAD", "0").strip().lower(),
            "lang": os.getenv("WHISPER_LANGUAGE", "en").strip().lower(),
        }
    else:
        _, wmod = _find_whisper_cpp()
        cfg = {
            "backend": "whisper_cpp",
            "model": wmod.name if wmod else "unknown",
            "flags": "-ml1-sow-ojf",
        }
    raw = json.dumps(cfg, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:8]


def validate_word_timestamps(
    words: Sequence[Mapping[str, Any] | WordToken],
    *,
    duration_s: Optional[float] = None,
) -> Dict[str, Any]:
    """Validate word ordering, bounds, coverage, and reject synthetic evenly-spaced timings."""
    items: List[Tuple[str, float, float]] = []
    for w in words:
        if isinstance(w, WordToken):
            txt, s, e = w.word.strip(), float(w.start), float(w.end)
        else:
            txt = str(w.get("word") or "").strip()
            s = float(w.get("start", -1.0))
            e = float(w.get("end", -1.0))
        if not txt:
            continue
        items.append((txt, s, e))

    if not items:
        return {
            "word_count": 0,
            "ordering_ok": True,
            "synthetic_detected": False,
            "median_word_dur_ms": 0.0,
            "coverage_ratio": 0.0,
        }

    durs: List[float] = []
    gaps: List[float] = []
    prev_s = -1.0
    prev_e = 0.0
    for idx, (txt, s, e) in enumerate(items):
        if s < -0.01 or e < s - 0.01:
            raise TranscriptionUnavailableError(
                f"Invalid word timestamp bounds for {txt!r}: start={s:.3f}, end={e:.3f}"
            )
        if idx > 0 and s < prev_s - 0.05:
            raise TranscriptionUnavailableError(
                f"Non-monotonic word timestamps at {txt!r}: {s:.3f} < {prev_s:.3f}"
            )
        durs.append(max(0.0, e - s))
        if idx > 0:
            gaps.append(s - prev_e)
        prev_s = s
        prev_e = e

    # Detect synthetic evenly-interpolated segment timings: >=6 words with virtually
    # identical per-word duration AND identical inter-word gap (spread <= 5ms).
    synthetic_detected = False
    if len(durs) >= 6:
        dur_spread = max(durs) - min(durs)
        gap_spread = (max(gaps) - min(gaps)) if gaps else 0.0
        if dur_spread <= 0.005 and gap_spread <= 0.005:
            synthetic_detected = True
            raise TranscriptionUnavailableError(
                "Rejected synthetic evenly-spaced word timestamps; real word-level timestamps required."
            )

    sorted_durs = sorted(durs)
    mid = len(sorted_durs) // 2
    med_dur = (
        sorted_durs[mid]
        if len(sorted_durs) % 2 == 1
        else (sorted_durs[mid - 1] + sorted_durs[mid]) / 2.0
    )
    span_end = max(e for _, _, e in items)
    ref_dur = max(float(duration_s or 0.0), span_end, 0.001)
    coverage = min(1.0, sum(durs) / ref_dur)
    return {
        "word_count": len(items),
        "ordering_ok": True,
        "synthetic_detected": synthetic_detected,
        "median_word_dur_ms": round(med_dur * 1000.0, 1),
        "min_word_dur_ms": round(min(durs) * 1000.0, 1),
        "max_word_dur_ms": round(max(durs) * 1000.0, 1),
        "coverage_ratio": round(coverage, 3),
    }


def transcribe_media_cached(
    video_path: str | Path,
    *,
    sha256: Optional[str] = None,
    cost_ledger: Optional[ExportCostLedger] = None,
    transcriber_fn: Optional[Callable[[Path], Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Return cached or freshly extracted word-level transcript (zero paid fallbacks)."""
    vp = Path(video_path).resolve()
    digest = sha256 or _file_sha256(vp)
    cfg_tag = _transcription_config_tag(transcriber_fn)
    # Cache keyed by audio/file SHA-256 + backend/model/VAD config so upgrades never serve stale timings.
    cache_file = _cache_dir() / f"{digest}.{cfg_tag}.words-v2.json"

    if cache_file.is_file():
        cached = json.loads(cache_file.read_text(encoding="utf-8"))
        cached["cache_hit"] = True
        if cost_ledger is not None:
            cost_ledger.record(
                stage="transcription",
                provider=str(cached.get("provider") or "cached_local_whisper"),
                model_or_op=str(cached.get("model") or "cached"),
                actual_spend_usd=0.0,
                commercial_cost_usd=0.0,
                elapsed_sec=0.0,
                units={"cache_hit": True, "sha256_12": digest[:12]},
            )
        return cached

    t0 = time.monotonic()
    with _TRANSCRIBE_LOCK:
        if cache_file.is_file():
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
            cached["cache_hit"] = True
            return cached

        if transcriber_fn is not None:
            result = dict(transcriber_fn(vp))
        elif importlib.util.find_spec("faster_whisper"):
            result = _run_local_faster_whisper(vp)
        else:
            wbin, wmod = _find_whisper_cpp()
            if wbin is not None and wmod is not None:
                result = _run_whisper_cpp(vp, wbin, wmod)
            else:
                raise TranscriptionUnavailableError(
                    "Local/LOQ word-level Whisper transcription is unavailable on this host. "
                    "Install faster-whisper or whisper-cli, or supply a cached word-level transcript JSON."
                )

        # Validate word timing quality (monotonic order, bounds, non-synthetic) before caching!
        all_words: List[Dict[str, Any]] = []
        for seg in result.get("segments") or []:
            for w in seg.get("words") or []:
                if isinstance(w, Mapping):
                    all_words.append(dict(w))
        if not all_words and isinstance(result.get("words"), list):
            all_words = [dict(w) for w in result["words"] if isinstance(w, Mapping)]
        if all_words:
            result["timing_qa"] = validate_word_timestamps(
                all_words,
                duration_s=float(result.get("duration_s") or 0.0),
            )

        elapsed = round(time.monotonic() - t0, 3)
        result["cache_hit"] = False
        result["sha256"] = digest
        result["config_tag"] = cfg_tag
        tmp = cache_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, cache_file)

    if cost_ledger is not None:
        cost_ledger.record(
            stage="transcription",
            provider=str(result.get("provider") or "local_whisper"),
            model_or_op=str(result.get("model") or "whisper"),
            actual_spend_usd=0.0,
            commercial_cost_usd=round(float(result.get("duration_s") or 0.0) * 0.000067, 6),
            elapsed_sec=elapsed,
            units={"cache_hit": False, "duration_s": result.get("duration_s"), "sha256_12": digest[:12]},
        )
    return result


def build_narrative_source_map_for_media(
    media_entries: Sequence[Mapping[str, Any]],
    *,
    analyze_media: bool = True,
    cost_ledger: Optional[ExportCostLedger] = None,
    transcriber_fn: Optional[Callable[[Path], Dict[str, Any]]] = None,
    on_select: Optional[Callable[[], None]] = None,
) -> Dict[str, Any]:
    """Run cached word-level transcription + Phase 2.5 narrative cut over 1+ owned media items.

    Preserves rejected alternate takes WITH their real word-level timestamps so
    `restore_alternate_take` can swap spans, realign captions, and re-export real frames & audio.
    """
    takes: List[TakeInput] = []
    take_words_by_source: Dict[str, List[Dict[str, Any]]] = {}
    take_meta_by_source: Dict[str, Dict[str, Any]] = {}
    tx_meta: List[Dict[str, Any]] = []

    for idx, entry in enumerate(media_entries):
        sid = str(entry["source_id"])
        vpath = Path(str(entry["path"])).resolve()
        provided_tx = entry.get("transcript")
        tx = (
            dict(provided_tx)
            if isinstance(provided_tx, Mapping)
            else transcribe_media_cached(
                vpath,
                sha256=entry.get("sha256"),
                cost_ledger=cost_ledger,
                transcriber_fn=transcriber_fn,
            )
        )
        words = load_whisper_words(tx, source_id=sid)
        vc = analyze_visual_cues(str(vpath)) if analyze_media else None
        dur = float(entry.get("duration") or (vc.duration if vc else 0.0) or (words[-1].end if words else 0.0))
        if dur <= 0.0:
            _, _, _, dur = probe_media_geometry(str(vpath))
        ac = analyze_audio_cues(str(vpath), duration=dur) if analyze_media else None
        takes.append(
            TakeInput(
                source_id=sid,
                video_path=str(vpath),
                words=tuple(words),
                duration=dur,
                order_index=idx,
                visual_cues=vc,
                audio_cues=ac,
            )
        )
        take_words_by_source[sid] = [
            {"word": w.word, "start": w.start, "end": w.end, "source_start": w.start, "source_end": w.end}
            for w in words
        ]
        take_meta_by_source[sid] = {
            "source_id": sid,
            "source_path": str(vpath),
            "duration": round(dur, 4),
            "text": " ".join(w.word for w in words),
            "words": take_words_by_source[sid],
        }
        tx_meta.append({
            "source_id": sid,
            "provider": tx.get("provider", "supplied"),
            "model": tx.get("model", "supplied"),
            "cache_hit": bool(tx.get("cache_hit", False)),
            "word_count": len(words),
        })

    if on_select:
        on_select()
    if len(takes) == 1:
        cut_map = plan_single_take_cut(takes[0])
        scores = []
    else:
        cut_map, scores = score_and_select_multi_takes(takes)

    sm_dict = cut_map.to_dict()
    kept_source_ids = {sp["source_id"] for sp in (sm_dict.get("spans") or [])}

    # Enrich alternate takes with exact span_id mapping (matching cluster/text similarity!) + source bounds + real words
    from difflib import SequenceMatcher

    kept_spans = list(sm_dict.get("spans") or [])
    default_span_id = kept_spans[0]["span_id"] if kept_spans else "span_1"

    def _best_matching_span_id(alt_text: str, explicit_span: Optional[str] = None) -> str:
        if explicit_span and any(sp.get("span_id") == explicit_span for sp in kept_spans):
            return explicit_span
        if len(kept_spans) <= 1 or not alt_text.strip():
            return default_span_id
        best_id, best_ratio = default_span_id, -1.0
        for sp in kept_spans:
            sp_text = (take_meta_by_source.get(str(sp.get("source_id") or "")) or {}).get("text", "")
            ratio = SequenceMatcher(None, alt_text.lower(), sp_text.lower()).ratio()
            if ratio > best_ratio:
                best_ratio = ratio
                best_id = str(sp["span_id"])
        return best_id

    enriched_alts: List[Dict[str, Any]] = []
    seen_alt_ids: set[str] = set()
    for rej in list(sm_dict.get("rejected_takes") or []):
        sid = str(rej.get("source_id") or "")
        if not sid or sid in seen_alt_ids:
            continue
        seen_alt_ids.add(sid)
        meta = take_meta_by_source.get(sid) or {}
        wlist = meta.get("words") or []
        s0 = float(rej.get("source_start", wlist[0]["start"] if wlist else 0.0))
        s1 = float(rej.get("source_end", (wlist[-1]["end"] + 0.12) if wlist else meta.get("duration", 1.0)))
        dur = float(meta.get("duration") or s1)
        s0 = max(0.0, min(dur, s0))
        s1 = max(s0 + 0.15, min(dur, s1))
        alt_text = str(rej.get("text") or meta.get("text") or "")
        enriched_alts.append({
            "take_id": f"alt_{sid}",
            "source_id": sid,
            "source_path": meta.get("source_path", ""),
            "span_id": _best_matching_span_id(alt_text, rej.get("replaced_span_id")),
            "source_start": round(s0, 4),
            "source_end": round(s1, 4),
            "duration": round(s1 - s0, 4),
            "text": alt_text,
            "reason": str(rej.get("reason") or "rejected_alternate_take"),
            "words": wlist,
        })

    # Ensure every non-kept uploaded take is always restorable as an alternate take
    for sid, meta in take_meta_by_source.items():
        if sid in kept_source_ids or sid in seen_alt_ids:
            continue
        wlist = meta.get("words") or []
        dur = float(meta.get("duration") or 1.0)
        s0 = max(0.0, float(wlist[0]["start"]) - 0.10) if wlist else 0.0
        s1 = min(dur, float(wlist[-1]["end"]) + 0.15) if wlist else dur
        alt_text = meta.get("text", "")
        enriched_alts.append({
            "take_id": f"alt_{sid}",
            "source_id": sid,
            "source_path": meta.get("source_path", ""),
            "span_id": _best_matching_span_id(alt_text),
            "source_start": round(s0, 4),
            "source_end": round(max(s0 + 0.15, s1), 4),
            "duration": round(max(0.15, s1 - s0), 4),
            "text": alt_text,
            "reason": "alternate_uploaded_take",
            "words": wlist,
        })

    sm_dict["rejected_takes"] = enriched_alts
    return {
        "source_map": sm_dict,
        "transcript": cut_map.to_transcript_dict(),
        "raw_sources": {t.source_id: t.video_path for t in takes},
        "alternate_takes": enriched_alts,
        "take_scores": [asdict(sc) for sc in scores],
        "transcription_meta": tx_meta,
    }


def materialize_source_map_video(
    source_map: Mapping[str, Any],
    raw_sources: Mapping[str, str],
    output_path: str | Path,
    *,
    fps: int = 30,
) -> Dict[str, Any]:
    """Assemble the exact versioned cut-master MP4 from `source_map` spans + validated `raw_sources`."""
    spans_raw = list(source_map.get("spans") or [])
    if not spans_raw:
        raise ValueError("Cannot materialize empty source_map")
    cut_spans: List[CutSpan] = []
    for idx, sp in enumerate(spans_raw):
        sid = str(sp.get("source_id") or "primary")
        spath = raw_sources.get(sid) or str(sp.get("source_path") or "")
        if not spath or not Path(spath).is_file():
            raise FileNotFoundError(f"Validated source media unavailable for source_id={sid!r}")
        cut_spans.append(
            CutSpan(
                span_id=str(sp.get("span_id") or f"span_{idx + 1}"),
                source_id=sid,
                source_path=str(Path(spath).resolve()),
                source_start=float(sp["source_start"]),
                source_end=float(sp["source_end"]),
                cut_start=float(sp.get("cut_start", 0.0)),
                cut_end=float(sp.get("cut_end", float(sp["source_end"]) - float(sp["source_start"]))),
                kept_pauses=tuple(sp.get("kept_pauses") or ()),
                reason=str(sp.get("reason") or ""),
            )
        )
    cut_map = SourceCutMap(
        spans=tuple(cut_spans),
        words=(),
        total_raw_duration=float(source_map.get("total_raw_duration") or sum(s.duration for s in cut_spans)),
        cut_duration=float(source_map.get("cut_duration") or sum(s.duration for s in cut_spans)),
    )
    return assemble_narrative_cut(cut_map, output_path, fps=fps, normalize_audio=True)


__all__ = [
    "TranscriptionUnavailableError",
    "build_narrative_source_map_for_media",
    "local_transcription_capabilities",
    "materialize_source_map_video",
    "transcribe_media_cached",
]
