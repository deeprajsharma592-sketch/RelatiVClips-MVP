"""One leased media job per worker, with rendering in a killable process group."""

import asyncio
from dataclasses import asdict
import json
import logging
import math
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from time import monotonic
import uuid

from sqlalchemy import select

from .database import session as db
from .database.models import TaskModel
from .services import dispatch, pipeline_metrics, worker_media
from .services import clip_diagnostics
from .services.transcription import select_transcription_provider
from .utils import residential_downloader


log = logging.getLogger("relativ.worker")
HEALTH = Path(tempfile.gettempdir()) / "relativ-worker.heartbeat"
STAGES = ("Starting processing", "Analyzing source", "Finding moments", "Preparing media",
          "Extracting clips", "Transcribing audio", "Selecting stories", "Framing clips",
          "Rendering clips", "Saving clips")
FAILED = "Processing failed. Please retry later."
_FACELESS_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_FACELESS_STAGE_LABELS = {
    1: "Planning 2D story",
    3: "Generating 2D keyframes",
    5: "Synthesizing narration",
    7: "Rendering 2D video",
    9: "Saving video",
}


def child_retry(returncode):
    """A native crash (signal) can be transient on the LOQ; requeue, don't fail."""
    return returncode is not None and returncode < 0


def failure(exc):
    from .services.source_guard import CHALLENGE

    if str(exc).startswith("YOUTUBE_AUTH_EXPIRED"):
        return dict(error=CHALLENGE)
    message = str(exc)
    if "couldn't download the audio" in message:
        return dict(error="Couldn't download YouTube audio. Please retry or upload the video.", retry=True)
    if message.startswith("Video segment download unavailable"):
        return dict(error="Couldn't download the YouTube video segment. Please retry or upload the video.", retry=True)
    if message.startswith("YOUTUBE_MEDIA_FORBIDDEN"):
        # A media CDN 403 is usually a stale player/PO-token moment, not a
        # permanent removal. One delayed job retry recovers it.
        return dict(error="YouTube refused the media download. Try again later or use Upload with the original file.", retry=True)
    for prefix, detail in (
        ("SOURCE_TOO_LONG", "This video exceeds the duration limit for your plan."),
        ("Selected timestamps exceed", "Select timestamps within the source video."),
        ("No usable moments in this range", "No usable moments in this range. Choose a longer section."),
        ("No complete clips in the selected time range", "No complete clips in the selected time range. Try a wider section."),
        ("Video duration unavailable", "Video duration unavailable. Enter exact start and end timestamps."),
        ("YOUTUBE_FORMAT_UNAVAILABLE", "No compatible video format was available. Use Upload with the original file."),
        ("GPU_RENDER_UNAVAILABLE", "GPU rendering is temporarily unavailable. Your credits were not used. Please retry in a few minutes."),
        ("Video unavailable", "This video is unavailable or was removed. Try a different link."),
        ("No usable speech", "No usable speech or clip moments found. Try a different video."),
        ("Caption translation unavailable", "Caption translation unavailable. Please retry."),
        ("NO_COMPLETE_STORIES", "No standalone clip passed the checks. Try a longer section with clear speech."),
        ("STORY_SELECTION_FAILED", "Story selection failed. Please retry later."),
        ("Rendering produced zero", "Video rendering failed. Please retry or upload the source."),
        ("No rendered clips", "No playable clips were rendered. Try a different source."),
        ("All clip render tasks timed out", "Clip rendering timed out. Try fewer clips."),
        ("We couldn't transcribe", "Transcription unavailable. Please retry later."),
        ("Transcription failed", "Transcription unavailable. Please retry later."),
        ("FACELESS_RENDER_FAILED", "Faceless 2D video rendering failed. Your credits were refunded. Please retry."),
        ("Narration synthesis failed", "Narration synthesis failed. Your credits were refunded. Please retry."),
        ("R2", "Media storage unavailable. Please retry later."),
    ):
        if message.startswith(prefix):
            return dict(error=detail)
    return dict(error=FAILED)


def _faceless_frame_map(plan: dict, frames: list) -> dict[str, Path]:
    """Reject incomplete image jobs before TTS and let dispatch refund the reservation."""
    frame_map: dict[str, Path] = {}
    for item in frames or ():
        if isinstance(item, dict):
            fid = str(item.get("frame_id") or item.get("id") or "").strip()
            is_fallback = bool(item.get("fallback"))
            raw_path = item.get("path")
        else:
            fid = str(getattr(item, "frame_id", "") or "").strip()
            is_fallback = bool(getattr(item, "fallback", False))
            raw_path = getattr(item, "path", None)
        if fid and not is_fallback and raw_path:
            candidate = Path(str(raw_path))
            if candidate.is_file() and candidate.stat().st_size > 0:
                frame_map[fid] = candidate

    expected = {frame["id"] for frame in plan.get("keyframes") or []}
    beats = plan.get("beats") or []
    if not expected or not expected.issubset(frame_map) or not beats or any(
        beat.get("frame_id") not in frame_map for beat in beats
    ):
        raise RuntimeError("FACELESS_RENDER_FAILED: incomplete image set")
    return frame_map


def _faceless_graphic_card(plan: dict, text: str, index: int, work_dir: Path) -> Path:
    """Typeset a real slide for each beat of an explicit image-free story."""
    from PIL import Image, ImageDraw, ImageFont

    words = text.split()
    if not words:
        raise RuntimeError("FACELESS_RENDER_FAILED: empty graphic card")
    palette = (plan.get("visual_bible") or {}).get("palette") or {}
    accent = str(palette.get("highlight") or "")
    if not _FACELESS_HEX_COLOR_RE.fullmatch(accent):
        accent = "#F4B942"
    canvas = Image.new("RGB", (1080, 1920), "#111318")
    draw = ImageDraw.Draw(canvas)
    fonts = Path(__file__).parent / "assets" / "fonts"
    face = "NotoSansDevanagari-Bold.ttf" if any("\u0900" <= c <= "\u097f" for c in text) else "Inter-Bold.ttf"
    for size in range(94, 33, -6):
        font = ImageFont.truetype(str(fonts / face), size)
        lines = [words[0]]
        for word in words[1:]:
            line = lines[-1] + " " + word
            if font.getlength(line) <= 880:
                lines[-1] = line
            else:
                lines.append(word)
        body = "\n".join(lines)
        left, top, right, bottom = draw.multiline_textbbox((0, 0), body, font=font, spacing=18)
        if right - left <= 884 and bottom - top <= 1080:
            break
    else:
        raise RuntimeError("FACELESS_RENDER_FAILED: graphic card text does not fit")
    y = (1800 - (bottom - top)) // 2
    draw.rectangle((96, y - 64, 240, y - 48), fill=accent)
    draw.multiline_text((96, y - top), body, font=font, fill="#FAF8F3", spacing=18)
    path = work_dir / f"card-{index}.png"
    canvas.save(path)
    return path


def _faceless_audio_duration(path: Path) -> float:
    """Word boundaries can end early or be missing. Measure the delivered track."""
    from .utils.config import FFPROBE_PATH
    import wave

    try:
        if path.suffix.lower() == ".wav":
            with wave.open(str(path), "rb") as audio:
                duration = audio.getnframes() / audio.getframerate()
        else:
            probe = subprocess.run(
                [FFPROBE_PATH, "-v", "error", "-show_entries", "format=duration",
                 "-of", "default=nw=1:nk=1", str(path)],
                capture_output=True, text=True, check=True, timeout=20,
            )
            duration = float(probe.stdout)
        if not math.isfinite(duration) or duration <= 0:
            raise ValueError("Invalid duration")
        return duration
    except (OSError, EOFError, wave.Error, ValueError, subprocess.SubprocessError) as exc:
        raise RuntimeError("Narration synthesis failed: cannot measure audio duration") from exc


def _render_faceless_2d_video(
    plan: dict,
    frames: list,
    audio_path: Path,
    duration_s: float,
    work_dir: Path,
) -> tuple[Path, Path]:
    """Render a pure-2D 1080x1920 H.264/AAC Faceless story MP4 + JPEG thumbnail via FFmpeg."""
    from .utils.config import FFMPEG_PATH

    ffmpeg_bin = FFMPEG_PATH or "ffmpeg"
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    audio_file = Path(audio_path)
    if not audio_file.is_file() or audio_file.stat().st_size == 0:
        raise RuntimeError("FACELESS_RENDER_FAILED: narration audio file is missing or empty")

    total_duration = max(1.0, float(duration_s or 1.0))

    frame_map = _faceless_frame_map(plan, frames) if frames else {}

    def _run_ffmpeg(cmd: list[str], stage: str) -> None:
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=300,
                check=False,
            )
        except Exception as exc:
            raise RuntimeError(f"FACELESS_RENDER_FAILED: {stage} failed to start: {exc}") from exc
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()
            raise RuntimeError(f"FACELESS_RENDER_FAILED: {stage} failed: {err[-300:]}")

    beats = list(plan.get("beats") or [])
    if not beats:
        beats = [{"id": "b1", "frame_id": "", "text": plan.get("script") or ""}]

    weights = [max(1, len(str(beat.get("text") or "").split())) for beat in beats]
    total_weight = sum(weights) or len(beats)
    beat_durations = [max(0.25, total_duration * (w / total_weight)) for w in weights]
    if len(beat_durations) > 1:
        prefix = sum(beat_durations[:-1])
        if total_duration - prefix >= 0.25:
            beat_durations[-1] = total_duration - prefix
    # Slight visual tail slack so `-shortest` ends cleanly on the narration track.
    beat_durations[-1] += 0.15

    segment_inputs: list[tuple[Path, float]] = []
    for beat, seg_dur in zip(beats, beat_durations):
        fid = str(beat.get("frame_id") or "").strip()
        img_path = frame_map.get(fid) if fid else None
        if img_path is None:
            img_path = _faceless_graphic_card(
                plan, str(beat.get("text") or ""), len(segment_inputs), work_dir,
            )
        segment_inputs.append((img_path, seg_dur))

    video_path = work_dir / "faceless_story.mp4"
    thumb_path = work_dir / "thumb.jpg"

    render_cmd: list[str] = [ffmpeg_bin, "-y"]
    filter_parts: list[str] = []
    for idx, (img_path, seg_dur) in enumerate(segment_inputs):
        render_cmd.extend(["-loop", "1", "-t", f"{seg_dur:.3f}", "-i", str(img_path)])
        out_label = "vout" if len(segment_inputs) == 1 else f"v{idx}"
        # Match the preview's focal point for punch-ins. Graphic cards already
        # contain text laid out for the entire portrait frame.
        crop = (beats[idx].get("crop") or {}) if frame_map else {}
        scale = max(1.0, min(1.9, float(crop.get("scale", 1))))
        x = max(0.08, min(0.92, float(crop.get("x", 0.5))))
        y = max(0.08, min(0.92, float(crop.get("y", 0.5))))
        filter_parts.append(
            f"[{idx}:v]scale={round(1080 * scale)}:{round(1920 * scale)}:force_original_aspect_ratio=increase,"
            f"crop=1080:1920:iw*{x}-540:ih*{y}-960,setsar=1,fps=30,format=yuv420p[{out_label}]"
        )
    audio_idx = len(segment_inputs)
    render_cmd.extend(["-i", str(audio_file)])
    if len(segment_inputs) > 1:
        concat_inputs = "".join(f"[v{idx}]" for idx in range(len(segment_inputs)))
        filter_parts.append(f"{concat_inputs}concat=n={len(segment_inputs)}:v=1:a=0[vout]")

    render_cmd.extend(
        [
            "-filter_complex", ";".join(filter_parts),
            "-map", "[vout]",
            "-map", f"{audio_idx}:a:0",
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            "-shortest",
            "-movflags", "+faststart",
            str(video_path),
        ]
    )
    _run_ffmpeg(render_cmd, "2D video composition")

    if not video_path.is_file() or video_path.stat().st_size == 0:
        raise RuntimeError("FACELESS_RENDER_FAILED: rendered MP4 file is missing or empty")

    _run_ffmpeg(
        [
            ffmpeg_bin,
            "-y",
            "-i", str(video_path),
            "-vframes", "1",
            "-q:v", "2",
            str(thumb_path),
        ],
        "thumbnail extraction",
    )
    if not thumb_path.is_file() or thumb_path.stat().st_size == 0:
        raise RuntimeError("FACELESS_RENDER_FAILED: thumbnail JPEG was not produced")

    return video_path, thumb_path


async def _run_faceless_story_job(claim, progress) -> dict:
    """Isolated pure-2D Faceless story worker pipeline (zero Three.js/WebGL)."""
    from .pipeline.faceless.images import DEFAULT_IMAGE_MODEL, generate_keyframes
    from .pipeline.faceless.story import generate_story_plan, normalize_style
    from .services.faceless_voice import resolve_faceless_voice

    options = dict((claim.payload or {}).get("options") or {})
    job_root = os.environ.get("RELATIV_JOB_DIR")
    work_dir = (
        Path(job_root) / "faceless"
        if job_root
        else Path(tempfile.mkdtemp(prefix="relativ-faceless-"))
    )
    work_dir.mkdir(parents=True, exist_ok=True)

    include_images = bool(options.get("include_images", True))
    image_model = str(options.get("image_model") or DEFAULT_IMAGE_MODEL).strip()
    if not include_images:
        image_model = "none"
    style = normalize_style(options.get("style"))

    progress("Planning 2D story", step=1)
    plan = await asyncio.to_thread(
        generate_story_plan,
        str(options.get("topic") or "").strip(),
        script=str(options.get("script") or "").strip(),
        style=style,
        niche=str(options.get("niche") or "crime_heist").strip(),
        goal=str(options.get("goal") or "max_views").strip(),
        ending_type=str(options.get("ending_type") or "cliffhanger_ab").strip(),
        language=str(options.get("language") or "en").strip() or "en",
        part_number=int(options.get("part_number") or 1),
        previous_choice=str(options.get("previous_choice") or "").strip(),
        image_model=image_model,
        keyframe_count=int(options.get("keyframe_count") or 6),
    )

    # A generic demo script is suitable for offline previews only. Never spend
    # the customer's image budget or settle a topic-only job against it.
    if plan.get("fallback") and not str(options.get("script") or "").strip():
        raise RuntimeError("FACELESS_RENDER_FAILED: story provider unavailable")

    progress("Generating 2D keyframes", step=3)
    frames = []
    if include_images and image_model.lower() != "none":
        frames_dir = work_dir / "frames"
        frames_dir.mkdir(parents=True, exist_ok=True)
        frames = await asyncio.to_thread(
            generate_keyframes,
            plan.get("keyframes") or [],
            visual_bible=plan.get("visual_bible"),
            model=image_model,
            cache_dir=frames_dir,
            max_workers=3,
        )

        _faceless_frame_map(plan, frames)

    progress("Synthesizing narration", step=5)
    audio_dir = work_dir / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    try:
        voice_result = await asyncio.to_thread(
            resolve_faceless_voice,
            plan["script"],
            output_dir=audio_dir,
            language=plan["language"],
            voice=options.get("voice"),
            allow_paid_fallback=True,
        )
    except Exception as exc:
        raise RuntimeError(f"Narration synthesis failed: {exc}") from exc

    audio_path = Path(voice_result.audio_path)
    if not audio_path.is_file() or audio_path.stat().st_size == 0:
        raise RuntimeError("Narration synthesis failed: audio output file is missing or empty")
    duration_s = await asyncio.to_thread(_faceless_audio_duration, audio_path)

    progress("Rendering 2D video", step=7)
    video_path, thumb_path = await asyncio.to_thread(
        _render_faceless_2d_video,
        plan,
        frames,
        audio_path,
        duration_s,
        work_dir,
    )

    clip_id = str(uuid.uuid4())
    sibling_thumb = video_path.with_name(f"{clip_id}_thumb.jpg")
    if thumb_path.is_file() and thumb_path.resolve() != sibling_thumb.resolve():
        shutil.copyfile(thumb_path, sibling_thumb)

    rounded_duration = round(duration_s, 3)
    return {
        "clip_id": clip_id,
        "file_path": str(video_path),
        "thumb_path": str(thumb_path),
        "start": 0.0,
        "end": rounded_duration,
        "duration_s": rounded_duration,
        "viral_title": str(plan["title"])[:200],
        "caption": plan["script"],
        "description": plan.get("winning_angle") or "",
        "hashtags": f"#{plan['style']} #relativ",
        "file_size_mb": round(video_path.stat().st_size / (1024 * 1024), 3),
        "edit_document": {
            "version": 2,
            "kind": "faceless_story",
            "style": plan["style"],
            "title": plan["title"],
            "keyframe_count": len(plan.get("keyframes") or []),
            "beat_count": len(plan.get("beats") or []),
        },
    }


async def _orchestrate(claim, progress, on_clip):
    if claim.kind == "faceless_story":
        return [await _run_faceless_story_job(claim, progress)]
    execution_id = str(uuid.uuid4())
    if claim.kind == "edit":
        from .pipeline.take_edit import run_edit
        key = claim.payload.get("source_key")
        source = (await asyncio.to_thread(worker_media.hydrate_source, claim.task_id, key)
                  if key else claim.source)
        try:
            return [await asyncio.to_thread(run_edit, execution_id, source, claim.payload["options"], progress)]
        finally:
            if key:
                Path(source).unlink(missing_ok=True)
    if claim.kind == "youtube":
        from .routers.youtube_router import run_youtube_orchestrator
        options = dict(claim.payload["options"])
        if claim.payload.get("settings_phase") == "source":
            options["consume_settings"] = lambda phase: dispatch.consume_settings(claim, phase)
        result = await run_youtube_orchestrator(
            execution_id, claim.source, progress, on_clip=on_clip,
            durable_task_id=claim.task_id, **options,
        )
    elif claim.kind == "local":
        from .routers.local_router import run_local_orchestrator
        with pipeline_metrics.timed("download"):
            source = await asyncio.to_thread(worker_media.hydrate_source, claim.task_id, claim.payload["source_key"])
        try:
            result = await run_local_orchestrator(
                execution_id, source, progress, on_clip=on_clip,
                **(claim.payload.get("options") or {}),
            )
        finally:
            Path(source).unlink(missing_ok=True)
    else:
        raise ValueError("Unknown job kind")
    return result["clips"][:claim.payload["reservation"]["requested_clips"]]


async def _stage(claim, clips):
    with pipeline_metrics.timed("storage"):
        rows = await asyncio.to_thread(worker_media.stage_clips, claim.task_id, claim.token, clips)
    for row, clip in zip(rows, clips, strict=True):
        if claim.kind == "edit" and clip.get("remotion_rendered") is True:
            from .services.edit_revision_source import retain
            await asyncio.to_thread(retain, clip, row)
        row["remotion_rendered"] = clip.get("remotion_rendered") is True
        row["hyperframes_rendered"] = clip.get("hyperframes_rendered") is True
    return rows


async def _flush(claim, reader):
    """Persist whatever the render child has written so far; never fail a job."""
    try:
        events = reader.drain()
        if events:
            await dispatch.record_diagnostics(claim, events)
    except Exception:
        log.warning("task=%s diagnostics unavailable", claim.task_id)


async def render(claim, progress):
    progressive = os.getenv("PIPELINE_PROGRESSIVE_CLIPS") == "1"
    loop = asyncio.get_running_loop()
    transfers = {}
    upload_lock = asyncio.Lock()

    async def deliver(rank, clip):
        async with upload_lock:
            try:
                row, = await _stage(claim, [clip])
            except Exception:
                clip_diagnostics.record(rank, "storage", "STAGE_FAILED")
                raise
            with pipeline_metrics.timed("publish_clip"):
                try:
                    return await dispatch.publish_clip(claim, rank, row)
                except Exception:
                    clip_diagnostics.record(rank, "storage", "PUBLISH_FAILED")
                    raise

    def on_clip(rank, clip):
        if rank not in transfers and 0 <= rank < claim.payload["reservation"]["requested_clips"]:
            transfers[rank] = asyncio.run_coroutine_threadsafe(deliver(rank, dict(clip)), loop)

    try:
        clips = await _orchestrate(claim, progress, on_clip if progressive else None)
        progress("", step=9)
    finally:
        if transfers:
            results = await asyncio.gather(*(asyncio.wrap_future(item) for item in transfers.values()),
                                           return_exceptions=True)
            for rank, result in zip(transfers, results):
                if isinstance(result, BaseException):
                    log.warning("task=%s rank=%s upload failed: %s", claim.task_id, rank, type(result).__name__)
    if transfers:
        if not any(result is True for result in results):
            clip_diagnostics.record(clip_diagnostics.JOB_SLOT, "storage", "PUBLISH_FAILED")
            raise RuntimeError("R2 publication failed")
        return []
    if not clips:
        raise RuntimeError("No rendered clips")
    return await _stage(claim, clips)


async def child():
    directory = Path(os.environ["RELATIV_JOB_DIR"])
    claim = dispatch.Claim(**json.load(sys.stdin))
    pipeline_metrics.start()
    if dispatch.role() == "premium":
        import threading
        from .services import transcription
        loop_thread = threading.get_ident()
        loop = asyncio.get_running_loop()

        def checkpoint(fingerprint, job_id=None):
            if threading.get_ident() == loop_thread:
                raise RuntimeError("RunPod submission must run off the event loop")
            future = asyncio.run_coroutine_threadsafe(dispatch.runpod_checkpoint(claim, fingerprint, job_id), loop)
            return future.result(timeout=30)

        transcription._checkpoint = checkpoint

    def progress(message, step=None, **kwargs):
        if isinstance(step, int) and 0 < step < len(STAGES):
            (directory / "step").write_text(str(step))
        selected = kwargs.get("clips_selected")
        if isinstance(selected, int) and selected > 0:
            (directory / "clips_selected").write_text(str(selected))

    try:
        outcome = {"clips": await render(claim, progress)}
    except Exception as exc:
        log.error(
            "task=%s render failed: %s: %s",
            claim.task_id,
            type(exc).__name__,
            str(exc)[:500],
        )
        log.debug("task=%s failure detail", claim.task_id, exc_info=True)
        outcome = failure(exc)
    timings = pipeline_metrics.snapshot()
    log.info("task=%s resources=%s", claim.task_id, pipeline_metrics.resources())
    if timings:
        outcome["timings"] = timings
    (directory / "result.json").write_text(json.dumps(outcome, allow_nan=False))


def _render_env(claim):
    """Isolate CPU resources per child, leaving the paid GPU cohorts unchanged."""
    if (os.getenv("AZURE_CPU_SEGMENTS") != "1" or os.getenv("PIPELINE_ROLE") != "premium"
            or claim.kind != "youtube" or os.getenv("JL_RENDER_ENABLED") == "1"):
        return {}
    from .services import runpod_render
    if runpod_render.enabled(claim.task_id):
        return {}
    return {"LOQ_CPU_SEGMENTS": "1", "PIPELINE_CLIP_PARALLELISM": "1"}


async def supervise(claim, directory):
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "backend.worker", "--execute", start_new_session=True,
        stdin=asyncio.subprocess.PIPE,
        env={**os.environ, **_render_env(claim), "RELATIV_JOB_DIR": str(directory), "TMPDIR": str(directory)},
    )
    diagnostics = clip_diagnostics.Reader(directory)
    try:
        process.stdin.write(json.dumps(asdict(claim)).encode())
        process.stdin.close()
        while process.returncode is None:
            try:
                await asyncio.wait_for(process.wait(), timeout=5)
            except asyncio.TimeoutError:
                step_file = directory / "step"
                step = int(step_file.read_text() or 0) if step_file.exists() else 0
                selected_file = directory / "clips_selected"
                selected = int(selected_file.read_text() or 0) if selected_file.exists() else None
                label = ("Recovering transcription" if any(directory.glob("recover-transcription-*"))
                         else {1: "Loading recording", 3: "Transcribing full recording",
                               5: "Editing pauses and retakes", 7: "Rendering finished video",
                               9: "Saving video"}.get(step, "Preparing Edit")
                         if claim.kind == "edit"
                         else _FACELESS_STAGE_LABELS.get(step, "Preparing Faceless story")
                         if claim.kind == "faceless_story"
                         else STAGES[step])
                hb_kwargs = {"clips_selected": selected} if selected else {}
                owned = await asyncio.wait_for(dispatch.heartbeat(
                    claim, step=step, progress=step * 10, label=label, **hb_kwargs), timeout=30)
                if not owned:
                    return None
                await _flush(claim, diagnostics)
                HEALTH.touch()
        await _flush(claim, diagnostics)
        if process.returncode:
            log.error("task=%s child exit=%s", claim.task_id, process.returncode)
            return dict(error=FAILED, retry=child_retry(process.returncode))
        return json.loads((directory / "result.json").read_text())
    finally:
        if process.returncode is None:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            await process.wait()
        else:
            # Child may exit immediately after a batch timeout while leaving
            # lingering FFmpeg/SSH helpers in its process group.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass


async def execute(claim):
    started = monotonic()
    log.info("task=%s kind=%s attempt=%s", claim.task_id, claim.kind, claim.attempt)
    with tempfile.TemporaryDirectory(prefix="relativ-job-") as directory:
        timeout = max(60, int(os.getenv("PIPELINE_JOB_TIMEOUT_SECONDS", "1800")))
        try:
            outcome = await asyncio.wait_for(supervise(claim, Path(directory)), timeout)
        except asyncio.TimeoutError:
            outcome = dict(error="Processing timed out. Please retry later.")
    if outcome is None:
        log.warning("task=%s lease lost", claim.task_id)
        return
    timings = outcome.setdefault("timings", [])
    timings.append({"stage": "processing", "duration_ms": round((monotonic() - started) * 1000)})
    status = await dispatch.finish(claim, **outcome)
    log.info("task=%s timings=%s", claim.task_id, timings)
    log.info("task=%s status=%s", claim.task_id, status)
    if claim.kind in ("local", "edit") and claim.payload.get("source_key") and status in {"complete", "failed"}:
        try:
            await asyncio.to_thread(worker_media.delete_source, claim.task_id, claim.payload["source_key"])
        except Exception:
            log.warning("task=%s source requires lifecycle cleanup", claim.task_id)


async def serve():
    pool = dispatch.role()
    if pool not in dispatch.POOLS:
        raise RuntimeError("Set PIPELINE_ROLE to free or premium")
    select_transcription_provider()
    worker_media._config("startup", source=True)
    if pool == "premium" and not residential_downloader.is_configured():
        raise RuntimeError("Premium worker requires an authenticated LOQ downloader")
    async with db.async_session() as session:
        await session.execute(select(TaskModel).limit(0))
    stopping = asyncio.Event()
    for signum in (signal.SIGINT, signal.SIGTERM):
        asyncio.get_running_loop().add_signal_handler(signum, stopping.set)
    log.info("Ready for %s jobs", pool)
    next_cleanup = 0.0
    while not stopping.is_set():
        try:
            if pool == "premium" and monotonic() >= next_cleanup:
                from .services.edit_revision_source import expire
                await asyncio.to_thread(expire)
                next_cleanup = monotonic() + 300
            claim = await dispatch.claim_next(pool)
            HEALTH.touch()
            if claim:
                await execute(claim)
                continue
            delay = 3
        except Exception as exc:
            log.error("%s worker error: %s", pool, type(exc).__name__)
            delay = 10
        try:
            await asyncio.wait_for(stopping.wait(), delay)
        except asyncio.TimeoutError:
            pass
    await db.engine.dispose()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    if sys.argv[1:] == ["--execute"]:
        asyncio.run(child())
        # Bypass CPython's ThreadPoolExecutor atexit join so a timed-out render
        # thread cannot wedge the child process after result.json is written.
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(0)
    asyncio.run(serve())
