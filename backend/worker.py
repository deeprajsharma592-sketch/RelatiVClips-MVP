"""One leased media job per worker, with rendering in a killable process group."""

import asyncio
from dataclasses import asdict
import json
import logging
import os
from pathlib import Path
import signal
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
        ("R2", "Media storage unavailable. Please retry later."),
    ):
        if message.startswith(prefix):
            return dict(error=detail)
    return dict(error=FAILED)


async def _orchestrate(claim, progress, on_clip):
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
                label = ("Recovering transcription" if any(directory.glob("recover-transcription-*"))
                         else {1: "Loading recording", 3: "Transcribing full recording",
                               5: "Editing pauses and retakes", 7: "Rendering finished video",
                               9: "Saving video"}.get(step, "Preparing Edit")
                         if claim.kind == "edit" else STAGES[step])
                owned = await asyncio.wait_for(dispatch.heartbeat(
                    claim, step=step, progress=step * 10, label=label), timeout=30)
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
            except ProcessLookupError:
                pass
            await process.wait()


async def execute(claim):
    started = monotonic()
    log.info("task=%s kind=%s attempt=%s", claim.task_id, claim.kind, claim.attempt)
    with tempfile.TemporaryDirectory(prefix="relativ-job-") as directory:
        timeout = max(60, int(os.getenv("PIPELINE_JOB_TIMEOUT_SECONDS", "3600")))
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
    asyncio.run(child() if sys.argv[1:] == ["--execute"] else serve())
