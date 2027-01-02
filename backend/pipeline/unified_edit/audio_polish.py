"""Audio polish & motion-synced SFX mixing for RelatiV's Unified Editing Engine.

Pure Python standard library + FFmpeg subprocess (`ffmpeg`, `ffprobe`) with zero
external Python dependencies so it runs identically on local dev, LOQ workers,
and minimal render containers.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, replace
import json
import logging
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

from .schema import CaptionBeat, Scene, UnifiedTimeline, load_timeline_file

log = logging.getLogger(__name__)

VALID_SFX_KINDS = frozenset({"whoosh", "hit"})
SFX_FILENAMES: Dict[str, str] = {
    "whoosh": "edit-whoosh.m4a",
    "hit": "edit-hit.m4a",
    "bed": "edit-bed.m4a",
}

DEFAULT_WHOOSH_GAIN_DB = -17.0
DEFAULT_HIT_GAIN_DB = -15.5
DEFAULT_BED_GAIN_DB = -28.0
WHOOSH_LEAD_SEC = 0.06
MIN_CUE_SPACING_SEC = 0.9
SIGNOFF_TAIL_SEC = 1.0
MAX_AV_SYNC_DELTA_MS = 35.0

_SIGNOFF_RE = re.compile(
    r"\b(?:"
    r"thanks?\s+(?:so\s+much\s+)?for\s+(?:watching|listening)|"
    r"thank\s+you\s+(?:so\s+much\s+)?for\s+(?:watching|listening)|"
    r"see\s+you\s+(?:all\s+)?(?:in\s+the\s+next|next\s+time|soon)|"
    r"until\s+next\s+time|"
    r"that'?s\s+(?:all|it)\s+for\s+(?:today|now)|"
    r"follow\s+for\s+more|"
    r"subscribe\s+for\s+more|"
    r"bye(?:\s+for\s+now)?"
    r")\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class SfxCue:
    """Single timed sound-effect placement."""

    at_sec: float
    kind: str
    gain_db: float = -16.0
    reason: str = ""

    def __post_init__(self) -> None:
        if self.kind not in VALID_SFX_KINDS:
            raise ValueError(
                f"Unsupported SfxCue kind {self.kind!r}; expected 'whoosh' or 'hit'"
            )
        if not math.isfinite(self.at_sec) or self.at_sec < 0.0:
            raise ValueError(f"SfxCue at_sec must be finite and >= 0.0, got {self.at_sec!r}")
        if not math.isfinite(self.gain_db):
            raise ValueError(f"SfxCue gain_db must be finite, got {self.gain_db!r}")


@dataclass(frozen=True)
class AudioMixPlan:
    """Complete dialogue polish + SFX + optional music bed mix plan."""

    dialogue_cleanup: bool = True
    highpass_hz: int = 80
    normalize_dialogue: bool = True
    cues: tuple[SfxCue, ...] = ()
    enable_bed: bool = False
    bed_gain_db: float = -28.0


@dataclass(frozen=True)
class MediaProbe:
    """Stream timing summary extracted via ffprobe."""

    has_video: bool
    has_audio: bool
    video_duration: float
    audio_duration: Optional[float]


@dataclass(frozen=True)
class AudioPolishResult:
    """Outcome and verification telemetry for apply_audio_polish."""

    output_path: Path
    plan: AudioMixPlan
    applied_cues: tuple[SfxCue, ...]
    skipped_cues: tuple[SfxCue, ...]
    bed_applied: bool
    has_audio: bool
    video_duration: float
    audio_duration: Optional[float]
    av_sync_delta_ms: float
    elapsed_sec: float
    ok: bool
    issues: tuple[str, ...]


def _resolve_binary(name: str, env_var: str) -> str:
    override = os.getenv(env_var, "").strip()
    if override:
        return override
    return shutil.which(name) or name


def _format_db(gain_db: float) -> str:
    if abs(gain_db - round(gain_db, 1)) < 1e-6:
        return f"{gain_db:.1f}dB"
    return f"{gain_db:g}dB"


def _format_sec(seconds: float) -> str:
    if abs(seconds - round(seconds, 1)) < 1e-6:
        return f"{seconds:.1f}"
    return f"{seconds:.3f}".rstrip("0").rstrip(".")


def _signoff_caption_windows(captions: Sequence[CaptionBeat]) -> List[Tuple[float, float]]:
    windows: List[Tuple[float, float]] = []
    for cap in captions:
        text = f"{cap.lead} {cap.hero}".strip()
        if text and _SIGNOFF_RE.search(text):
            windows.append((max(0.0, float(cap.start) - 0.12), float(cap.end)))
    return windows


def _scene_has_signoff_or_mute(scene: Scene) -> bool:
    p = scene.params or {}
    if bool(p.get("mute_sfx", False)):
        return True
    # Respect quiet / reflective story intensity beats by suppressing jarring transition SFX
    if str(p.get("intensity", "")).strip().lower() in ("quiet", "reflective"):
        return True
    chunks: List[str] = [
        str(p.get("kicker", "")),
        str(p.get("hero", "")),
        str(p.get("label", "")),
    ]
    for line in p.get("lines") or ():
        if isinstance(line, Mapping):
            chunks.append(str(line.get("inline_prefix", "")))
            chunks.append(str(line.get("text", "")))
    text = " ".join(c for c in chunks if c).strip()
    return bool(text and _SIGNOFF_RE.search(text))


def _is_blocked_signoff_or_tail(
    cue_at: float,
    scene: Scene,
    duration: float,
    signoff_windows: Sequence[Tuple[float, float]],
) -> bool:
    if duration > 0.0:
        tail_cutoff = max(0.0, duration - SIGNOFF_TAIL_SEC)
        if cue_at >= tail_cutoff - 1e-6 or scene.start >= tail_cutoff - 1e-6:
            return True
    if _scene_has_signoff_or_mute(scene):
        return True
    for win_start, win_end in signoff_windows:
        if win_start - 1e-6 <= cue_at <= win_end + 1e-6:
            return True
        if win_start - 1e-6 <= scene.start <= win_end + 1e-6:
            return True
    return False


def _candidate_cue_for_scene(scene: Scene) -> Optional[SfxCue]:
    prim = scene.primitive
    params = scene.params or {}

    if prim == "editorial_cutout":
        return SfxCue(
            at_sec=max(0.0, round(scene.start - WHOOSH_LEAD_SEC, 4)),
            kind="whoosh",
            gain_db=DEFAULT_WHOOSH_GAIN_DB,
            reason=f"{scene.id}:editorial_cutout",
        )

    if prim == "full_bleed_broll":
        return SfxCue(
            at_sec=max(0.0, round(scene.start - WHOOSH_LEAD_SEC, 4)),
            kind="whoosh",
            gain_db=DEFAULT_WHOOSH_GAIN_DB,
            reason=f"{scene.id}:full_bleed_broll",
        )

    if prim == "concept_diagram":
        diagram_kind = str(params.get("diagram_kind", "arc_flow")).strip().lower()
        if diagram_kind == "comparison":
            return SfxCue(
                at_sec=max(0.0, round(scene.start, 4)),
                kind="hit",
                gain_db=DEFAULT_HIT_GAIN_DB,
                reason=f"{scene.id}:comparison_reveal",
            )
        return SfxCue(
            at_sec=max(0.0, round(scene.start - WHOOSH_LEAD_SEC, 4)),
            kind="whoosh",
            gain_db=DEFAULT_WHOOSH_GAIN_DB,
            reason=f"{scene.id}:concept_diagram:{diagram_kind}",
        )

    if prim == "kinetic_typo":
        return SfxCue(
            at_sec=max(0.0, round(scene.start, 4)),
            kind="hit",
            gain_db=DEFAULT_HIT_GAIN_DB,
            reason=f"{scene.id}:kinetic_typo",
        )

    if prim == "speaker_camera":
        motion = str(params.get("motion", "none")).strip().lower()
        if motion == "punch_in":
            return SfxCue(
                at_sec=max(0.0, round(scene.start, 4)),
                kind="hit",
                gain_db=DEFAULT_HIT_GAIN_DB,
                reason=f"{scene.id}:punch_in",
            )

    return None


def _downsample_cues(cues: Sequence[SfxCue], max_cues: int) -> tuple[SfxCue, ...]:
    if max_cues <= 0:
        return ()
    if len(cues) <= max_cues:
        return tuple(cues)
    if max_cues == 1:
        return (cues[0],)
    span = len(cues) - 1
    chosen = [cues[round(i * span / (max_cues - 1))] for i in range(max_cues)]
    return tuple(chosen)


def derive_audio_plan(
    timeline: UnifiedTimeline,
    *,
    enable_bed: bool = False,
    max_cues: int = 10,
) -> AudioMixPlan:
    """Derive restrained, motion-synced SFX cues from a UnifiedTimeline."""
    if max_cues <= 0 or not timeline.scenes:
        return AudioMixPlan(cues=(), enable_bed=enable_bed)

    signoff_windows = _signoff_caption_windows(timeline.captions)
    sorted_scenes = sorted(timeline.scenes, key=lambda s: (s.start, s.end))

    spaced_cues: List[SfxCue] = []
    for scene in sorted_scenes:
        cue = _candidate_cue_for_scene(scene)
        if cue is None:
            continue
        if _is_blocked_signoff_or_tail(cue.at_sec, scene, float(timeline.duration), signoff_windows):
            continue
        if spaced_cues and (cue.at_sec - spaced_cues[-1].at_sec) < (MIN_CUE_SPACING_SEC - 1e-6):
            continue
        spaced_cues.append(cue)

    capped = _downsample_cues(spaced_cues, max_cues)
    return AudioMixPlan(
        dialogue_cleanup=True,
        highpass_hz=80,
        normalize_dialogue=True,
        cues=capped,
        enable_bed=enable_bed,
        bed_gain_db=DEFAULT_BED_GAIN_DB,
    )


def resolve_audio_inputs(
    plan: AudioMixPlan,
    sfx_paths: Mapping[str, Path | str],
) -> Tuple[List[Tuple[SfxCue, Path]], Optional[Path]]:
    """Resolve ordered SFX cue inputs and optional bed path present in sfx_paths."""
    active_cues: List[Tuple[SfxCue, Path]] = []
    for cue in plan.cues:
        raw = sfx_paths.get(cue.kind)
        if raw:
            active_cues.append((cue, Path(raw)))

    bed_path: Optional[Path] = None
    if plan.enable_bed:
        raw_bed = sfx_paths.get("bed")
        if raw_bed:
            bed_path = Path(raw_bed)

    return active_cues, bed_path


def build_ffmpeg_audio_filtergraph(
    plan: AudioMixPlan,
    sfx_paths: Mapping[str, Path | str],
    target_duration: float,
    *,
    has_dialogue: bool = True,
) -> str:
    """Build the FFmpeg -filter_complex string for dialogue polish, SFX cues, and optional bed."""
    dur = float(target_duration)
    if not math.isfinite(dur) or dur <= 0.0:
        raise ValueError(f"target_duration must be finite and > 0, got {target_duration!r}")

    active_cues, bed_path = resolve_audio_inputs(plan, sfx_paths)
    chains: List[str] = []

    if has_dialogue:
        dlg_parts = [
            "[0:a]aresample=48000",
            "aformat=channel_layouts=stereo",
            "asetpts=PTS-STARTPTS",
        ]
        if plan.dialogue_cleanup:
            if plan.highpass_hz > 0:
                dlg_parts.append(f"highpass=f={int(plan.highpass_hz)}")
            dlg_parts.append("afftdn=nf=-25")
        if plan.normalize_dialogue:
            dlg_parts.append("dynaudnorm=f=150:g=15:p=0.90")
        dlg_parts.append(f"apad=whole_dur={dur:.6f}")
        dlg_parts.append(f"atrim=0:{dur:.6f}")
        dlg_parts.append("asetpts=PTS-STARTPTS[dlg]")
        chains.append(",".join(dlg_parts))
    else:
        chains.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{dur:.6f},asetpts=PTS-STARTPTS[dlg]")

    mix_labels = ["[dlg]"]
    input_idx = 1

    for cue_idx, (cue, _path) in enumerate(active_cues):
        delay_ms = max(0, int(round(cue.at_sec * 1000.0)))
        gain_str = _format_db(cue.gain_db)
        label = f"[sfx{cue_idx}]"
        chains.append(
            f"[{input_idx}:a]aresample=48000,aformat=channel_layouts=stereo,asetpts=PTS-STARTPTS,"
            f"adelay={delay_ms}|{delay_ms},volume={gain_str}{label}"
        )
        mix_labels.append(label)
        input_idx += 1

    if bed_path is not None:
        fade_in = min(0.4, dur * 0.25)
        fade_out_d = min(0.8, max(0.05, dur - fade_in))
        fade_out_st = max(0.0, dur - fade_out_d)
        bed_gain_str = _format_db(plan.bed_gain_db)
        chains.append(
            f"[{input_idx}:a]aresample=48000,aformat=channel_layouts=stereo,asetpts=PTS-STARTPTS,"
            f"atrim=0:{dur:.6f},asetpts=PTS-STARTPTS,volume={bed_gain_str},"
            f"afade=t=in:d={_format_sec(fade_in)},afade=t=out:st={fade_out_st:.3f}:d={_format_sec(fade_out_d)}[bed]"
        )
        mix_labels.append("[bed]")
        input_idx += 1

    n_inputs = len(mix_labels)
    if n_inputs > 1:
        chains.append(
            f"{''.join(mix_labels)}amix=inputs={n_inputs}:duration=first:dropout_transition=0:normalize=0,"
            f"alimiter=limit=0.95:level=false:latency=true,atrim=0:{dur:.6f},asetpts=PTS-STARTPTS[aout]"
        )
    else:
        chains.append(
            f"[dlg]alimiter=limit=0.95:level=false:latency=true,atrim=0:{dur:.6f},asetpts=PTS-STARTPTS[aout]"
        )

    return ";".join(chains)


def _stream_duration(stream: Optional[Mapping[str, object]], fallback: float) -> Optional[float]:
    if not stream:
        return None
    raw_dur = stream.get("duration")
    if raw_dur is not None:
        try:
            val = float(raw_dur)  # type: ignore[arg-type]
            if math.isfinite(val) and val > 0.0:
                return val
        except (TypeError, ValueError):
            pass
    raw_ts = stream.get("duration_ts")
    raw_tb = stream.get("time_base")
    if raw_ts is not None and raw_tb:
        try:
            num, _, den = str(raw_tb).partition("/")
            val = float(raw_ts) * float(num) / max(1.0, float(den or 1.0))  # type: ignore[arg-type]
            if math.isfinite(val) and val > 0.0:
                return val
        except (TypeError, ValueError):
            pass
    return fallback if fallback > 0.0 else None


def probe_media(path: str | Path) -> MediaProbe:
    """Inspect video and audio durations using ffprobe."""
    ffprobe_bin = _resolve_binary("ffprobe", "FFPROBE_PATH")
    cmd = [
        ffprobe_bin,
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_streams",
        "-show_format",
        str(path),
    ]
    raw = subprocess.check_output(cmd, text=True)
    info = json.loads(raw)
    streams = info.get("streams") or []
    vstream = next((s for s in streams if s.get("codec_type") == "video"), None)
    astream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if vstream is None:
        raise RuntimeError(f"No video stream found in {path}")

    fmt_dur = float((info.get("format") or {}).get("duration") or 0.0)
    v_dur = _stream_duration(vstream, fmt_dur) or 0.0
    a_dur = _stream_duration(astream, fmt_dur) if astream is not None else None
    return MediaProbe(
        has_video=True,
        has_audio=astream is not None,
        video_duration=v_dur,
        audio_duration=a_dur,
    )


def _discover_sfx_paths(sfx_dir: Path, plan: AudioMixPlan) -> Tuple[Dict[str, Path], List[SfxCue]]:
    available: Dict[str, Path] = {}
    needed_kinds = {cue.kind for cue in plan.cues}
    for kind in sorted(needed_kinds):
        filename = SFX_FILENAMES.get(kind)
        if not filename:
            continue
        candidate = sfx_dir / filename
        if candidate.is_file():
            available[kind] = candidate
        else:
            log.warning("Missing SFX asset %s at %s; skipping %s cues", filename, candidate, kind)

    if plan.enable_bed:
        bed_file = sfx_dir / SFX_FILENAMES["bed"]
        if bed_file.is_file():
            available["bed"] = bed_file
        else:
            log.warning("Missing music bed asset at %s; continuing without bed", bed_file)

    skipped = [cue for cue in plan.cues if cue.kind not in available]
    return available, skipped


def apply_audio_polish(
    video_path: str | Path,
    output_path: str | Path,
    timeline: Optional[UnifiedTimeline],
    *,
    plan: Optional[AudioMixPlan] = None,
    sfx_dir: Optional[str | Path] = None,
    enable_bed: bool = False,
) -> AudioPolishResult:
    """Apply dialogue polish and motion-synced SFX to video_path with lossless video copy."""
    t0 = time.monotonic()
    src_path = Path(video_path).resolve()
    if not src_path.is_file():
        raise FileNotFoundError(f"Source video not found: {src_path}")

    out_path = Path(output_path).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    if plan is None:
        if timeline is None:
            raise ValueError("Either timeline or plan must be provided")
        effective_plan = derive_audio_plan(timeline, enable_bed=enable_bed)
    else:
        effective_plan = (
            replace(plan, enable_bed=True) if (enable_bed and not plan.enable_bed) else plan
        )

    resolved_sfx_dir = (
        Path(sfx_dir).resolve() if sfx_dir is not None else Path(__file__).resolve().parents[1]
    )
    src_probe = probe_media(src_path)
    target_duration = (
        src_probe.video_duration
        if src_probe.video_duration > 0.0
        else (float(timeline.duration) if timeline is not None else 0.0)
    )
    if target_duration <= 0.0:
        raise ValueError(f"Could not determine positive duration for {src_path}")

    available_sfx, skipped_cues = _discover_sfx_paths(resolved_sfx_dir, effective_plan)
    active_cues_with_paths, bed_path = resolve_audio_inputs(effective_plan, available_sfx)
    applied_cues = tuple(cue for cue, _ in active_cues_with_paths)
    bed_applied = bed_path is not None

    ffmpeg_bin = _resolve_binary("ffmpeg", "FFMPEG_PATH")
    tmp_out = out_path.with_name(f".{out_path.stem}.tmp.{os.getpid()}{out_path.suffix or '.mp4'}")

    try:
        if not src_probe.has_audio and not applied_cues and not bed_applied:
            cmd = [
                ffmpeg_bin,
                "-nostdin",
                "-v",
                "error",
                "-y",
                "-i",
                str(src_path),
                "-map",
                "0:v",
                "-c:v",
                "copy",
                "-movflags",
                "+faststart",
                str(tmp_out),
            ]
            expect_audio = False
        else:
            filtergraph = build_ffmpeg_audio_filtergraph(
                effective_plan,
                available_sfx,
                target_duration,
                has_dialogue=src_probe.has_audio,
            )
            cmd = [ffmpeg_bin, "-nostdin", "-v", "error", "-y", "-i", str(src_path)]
            for _cue, cue_path in active_cues_with_paths:
                cmd.extend(["-i", str(cue_path)])
            if bed_path is not None:
                cmd.extend(["-stream_loop", "-1", "-i", str(bed_path)])
            cmd.extend(
                [
                    "-filter_complex",
                    filtergraph,
                    "-map",
                    "0:v",
                    "-map",
                    "[aout]",
                    "-c:v",
                    "copy",
                    "-c:a",
                    "aac",
                    "-b:a",
                    "192k",
                    "-movflags",
                    "+faststart",
                    str(tmp_out),
                ]
            )
            expect_audio = True

        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0 or not tmp_out.is_file() or tmp_out.stat().st_size == 0:
            raise RuntimeError(
                f"FFmpeg audio polish failed (rc={proc.returncode}): {proc.stderr.strip()}"
            )
        tmp_out.replace(out_path)
    finally:
        if tmp_out.exists():
            tmp_out.unlink(missing_ok=True)

    out_probe = probe_media(out_path)
    issues: List[str] = []
    if abs(out_probe.video_duration - target_duration) > 0.12:
        issues.append(
            f"Video duration drift: got {out_probe.video_duration:.3f}s, expected {target_duration:.3f}s"
        )
    if expect_audio and not out_probe.has_audio:
        issues.append("Expected audio stream is missing in output")

    av_delta_ms = 0.0
    if expect_audio and out_probe.has_audio:
        if out_probe.audio_duration is None:
            issues.append("Output audio duration could not be probed")
        else:
            av_delta_ms = abs(out_probe.video_duration - out_probe.audio_duration) * 1000.0
            if av_delta_ms > MAX_AV_SYNC_DELTA_MS:
                issues.append(
                    f"Audio/video duration delta {av_delta_ms:.1f}ms exceeds {MAX_AV_SYNC_DELTA_MS:.1f}ms"
                )

    elapsed = time.monotonic() - t0
    return AudioPolishResult(
        output_path=out_path,
        plan=effective_plan,
        applied_cues=applied_cues,
        skipped_cues=tuple(skipped_cues),
        bed_applied=bed_applied,
        has_audio=out_probe.has_audio,
        video_duration=out_probe.video_duration,
        audio_duration=out_probe.audio_duration,
        av_sync_delta_ms=av_delta_ms,
        elapsed_sec=elapsed,
        ok=(len(issues) == 0),
        issues=tuple(issues),
    )


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Apply dialogue cleanup, normalization, and motion-synced SFX to a rendered MP4."
    )
    parser.add_argument("--video", required=True, help="Path to input MP4 video")
    parser.add_argument("--timeline", required=True, help="Path to UnifiedTimeline JSON file")
    parser.add_argument("--out", required=True, help="Path to output MP4 video")
    parser.add_argument("--bed", action="store_true", help="Mix subtle background bed (-28 dB)")
    parser.add_argument("--sfx-dir", default="", help="Optional directory containing edit-*.m4a assets")
    parser.add_argument("--max-cues", type=int, default=10, help="Maximum SFX cues (default 10)")
    parser.add_argument("--no-cleanup", action="store_true", help="Disable highpass + afftdn cleanup")
    parser.add_argument("--no-normalize", action="store_true", help="Disable dynaudnorm normalization")
    args = parser.parse_args(argv)

    timeline = load_timeline_file(Path(args.timeline).resolve())
    plan = derive_audio_plan(timeline, enable_bed=args.bed, max_cues=args.max_cues)
    if args.no_cleanup or args.no_normalize:
        plan = replace(
            plan,
            dialogue_cleanup=not args.no_cleanup,
            normalize_dialogue=not args.no_normalize,
        )

    res = apply_audio_polish(
        args.video,
        args.out,
        timeline,
        plan=plan,
        sfx_dir=args.sfx_dir or None,
        enable_bed=args.bed,
    )
    summary = {
        "ok": res.ok,
        "output": str(res.output_path),
        "applied_cues": [
            {"at_sec": c.at_sec, "kind": c.kind, "gain_db": c.gain_db, "reason": c.reason}
            for c in res.applied_cues
        ],
        "skipped_cues": len(res.skipped_cues),
        "bed_applied": res.bed_applied,
        "has_audio": res.has_audio,
        "video_duration": round(res.video_duration, 3),
        "audio_duration": round(res.audio_duration, 3) if res.audio_duration is not None else None,
        "av_sync_delta_ms": round(res.av_sync_delta_ms, 2),
        "elapsed_sec": round(res.elapsed_sec, 2),
        "issues": list(res.issues),
    }
    print(json.dumps(summary, indent=2))
    return 0 if res.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
