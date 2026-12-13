"""Shared single-video ingestion, transcript, signal fusion, and narrative segmentation."""
from __future__ import annotations

import copy
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .sandbox import AuditSandbox


@dataclass
class SharedIngest:
    url: str
    video_id: str
    duration_s: float
    source_kind: str
    transcript: dict[str, Any]
    segments: list[dict[str, Any]]
    moments: list[Any]
    raw_signals: dict[str, Any]
    heat_scores: list[float]
    narrative_units: list[Any]
    video_meta: dict[str, Any]
    info: dict[str, Any]
    ingest_elapsed_s: float
    visual_cues: list[list[float]] = field(default_factory=list)

    def clone_inputs(self) -> tuple[list[dict[str, Any]], list[Any], dict[str, Any], dict[str, Any], list[float], list[Any], dict[str, Any]]:
        """Return isolated deep copies so no competing model can mutate shared state."""
        return (
            copy.deepcopy(self.segments),
            copy.deepcopy(self.moments),
            copy.deepcopy(self.raw_signals),
            copy.deepcopy(self.video_meta),
            list(self.heat_scores),
            copy.deepcopy(self.narrative_units),
            copy.deepcopy(self.info),
        )


def _fetch_video_title(url: str, video_id: str) -> str:
    try:
        from backend.routers.youtube_router import _get_youtube_video_title
        title = _get_youtube_video_title(video_id) if video_id else None
        if title:
            return str(title)
    except Exception:
        pass
    try:
        import yt_dlp
        with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True}) as ydl:
            extracted = ydl.extract_info(url, download=False)
            if extracted and extracted.get("title"):
                return str(extracted["title"])
    except Exception:
        pass
    return f"YouTube {video_id or 'Video'}"


def _downmix_for_signals(src: str, work_dir: Path) -> Path:
    """Transcode to mono 16 kHz WAV so librosa/soundfile cannot exhaust RAM on long videos."""
    import subprocess

    src_p = Path(src)
    work_dir.mkdir(parents=True, exist_ok=True)
    out = work_dir / f"{src_p.stem}_signals16k.wav"
    if out.exists() and out.stat().st_size > 0:
        return out
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(src_p),
         "-ac", "1", "-ar", "16000", "-vn", str(out)],
        check=True,
        timeout=900,
    )
    return out


def run_shared_ingest(
    url: str,
    sandbox: AuditSandbox,
    log: logging.Logger,
    *,
    run_id: str,
    audit_niche: str = "general",
    signal_mode: str = "sound",
) -> SharedIngest:
    """Ingest, transcribe, and compute audio/engagement signals ONCE for all models.

    ``signal_mode`` controls which non-transcript signals the selector receives:
    ``transcript`` (transcript density only), ``sound`` (+ audio energy),
    ``video`` (+ visual activity), or ``full`` (production equivalent of sound).
    """
    import time

    signal_mode = (signal_mode or "sound").strip().lower()
    if signal_mode == "full":
        signal_mode = "sound"
    if signal_mode not in {"transcript", "sound", "video"}:
        raise ValueError(f"Unknown signal_mode: {signal_mode!r}")

    from backend.pipeline.moment_detector import detect_moments
    from backend.pipeline.transcript_fetcher import _download_audio, _extract_video_id
    from backend.segmentation import build_narrative_units
    from backend.signals import (
        extract_transcript_density_signal,
        fetch_youtube_replay_signal,
        fuse_signals,
    )
    import engine_config

    started = time.monotonic()
    video_id = _extract_video_id(url) or f"yt_{run_id[:8]}"
    ingest_task_id = f"audit_ingest_{video_id}_{run_id[:8]}"

    with sandbox.isolated_paths("ingest"):
        log.info("Shared ingest: running detect_moments once for %s (%s)", url, video_id)
        moments, info = detect_moments(
            source=url,
            task_id=ingest_task_id,
            log=lambda msg: log.info("  [ingest] %s", msg),
        )
        if not moments:
            raise RuntimeError(f"Shared ingest failed: detect_moments returned no moments (info={info.get('error')})")

        transcript = info.get("transcript") or {}
        segments = transcript.get("segments") or []
        dur_s = float(info.get("duration_s") or (segments[-1].get("end", 0.0) if segments else 0.0))

        title = transcript.get("title") or _fetch_video_title(url, video_id)
        if isinstance(transcript, dict) and title and not transcript.get("title"):
            transcript["title"] = title
        info["title"] = title
        info["creative_options"] = {"niche": audit_niche}
        info["niche"] = audit_niche

        want_audio = signal_mode in {"sound", "video"}
        want_video = signal_mode == "video"
        log.info("Signal mode: %s (audio=%s video=%s)", signal_mode, want_audio, want_video)

        raw_signals: dict[str, Any] = {
            "youtube_replay": fetch_youtube_replay_signal(url),
            "transcript_density": extract_transcript_density_signal(transcript, dur_s),
        }
        if want_audio and engine_config.env_bool("AUDIO_ENERGY_ENABLED", True) and not info.get("audio_path"):
            try:
                audio = _download_audio(url, ingest_task_id, lambda msg: log.info("  [ingest-audio] %s", msg))
                if audio:
                    info["audio_path"] = str(audio)
            except Exception as exc:
                log.warning("Shared ingest audio download skipped (%s): %s", type(exc).__name__, exc)

        if want_audio and engine_config.env_bool("AUDIO_ENERGY_ENABLED", True) and info.get("audio_path"):
            try:
                from backend.signals.audio_energy import _extract_audio_energy_raw

                signal_audio = _downmix_for_signals(info["audio_path"], sandbox.temp_root)
                log.info("  [ingest-audio] Signal audio downmixed: %s", signal_audio.name)
                raw_signals["audio_energy"] = _extract_audio_energy_raw(str(signal_audio))
            except Exception as exc:
                log.warning("Shared ingest audio_energy skipped (%s): %s", type(exc).__name__, exc)

        visual_cues: list[list[float]] = []
        if want_video:
            try:
                from .visual_signal import compute_visual_activity, find_source_video

                source = find_source_video(video_id)
                if source is None:
                    log.warning("Visual signal skipped: no cached source video for %s", video_id)
                else:
                    log.info("  [ingest-video] Analyzing visual activity: %s", source)
                    visual = compute_visual_activity(source)
                    raw_signals["visual_activity"] = visual.series
                    visual_cues = visual.cues
                    log.info(
                        "  [ingest-video] %d visual buckets from %s",
                        len(visual.series),
                        source.name,
                    )
            except Exception as exc:
                log.warning("Shared ingest visual_activity skipped (%s): %s", type(exc).__name__, exc)

        fusion_res = fuse_signals(raw_signals, dur_s)
        raw_heat = getattr(fusion_res, "heat_scores", None)
        heat_scores = [float(x) for x in (raw_heat if raw_heat is not None else [])]
        narrative_units = build_narrative_units(transcript)

    video_meta = {
        "title": title,
        "duration_s": dur_s,
        "source": info.get("source", "unknown"),
        "language": transcript.get("language") or info.get("language") or "en",
        "niche": audit_niche,
        "content_type": info.get("content_type", "story"),
        "story_plan": info.get("story_plan") or {},
    }

    elapsed = time.monotonic() - started
    snapshot_path = sandbox.ingest_dir / f"{video_id}_snapshot.json"
    snapshot_payload = {
        "url": url,
        "video_id": video_id,
        "title": title,
        "duration_s": dur_s,
        "source_kind": info.get("source", "unknown"),
        "segments_count": len(segments),
        "moments_count": len(moments),
        "narrative_units_count": len(narrative_units),
        "has_audio_energy": bool(raw_signals.get("audio_energy")),
        "has_visual_activity": bool(raw_signals.get("visual_activity")),
        "visual_cues_count": len(visual_cues),
        "ingest_elapsed_s": round(elapsed, 2),
    }
    snapshot_path.write_text(json.dumps(snapshot_payload, indent=2), encoding="utf-8")
    log.info(
        "Shared ingest complete in %.1fs: title=%r, dur=%.1fs, segs=%d, base_moments=%d, audio_cues=%d, visual_cues=%d",
        elapsed,
        title,
        dur_s,
        len(segments),
        len(moments),
        len(raw_signals.get("audio_energy") or []),
        len(visual_cues),
    )

    return SharedIngest(
        url=url,
        video_id=video_id,
        duration_s=dur_s,
        source_kind=str(info.get("source") or "unknown"),
        transcript=transcript,
        segments=segments,
        moments=moments,
        raw_signals=raw_signals,
        heat_scores=heat_scores,
        narrative_units=narrative_units,
        video_meta=video_meta,
        info=info,
        ingest_elapsed_s=elapsed,
        visual_cues=visual_cues,
    )
