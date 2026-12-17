"""Optional Linux LOQ slot. Only the short-lived child may acquire a lease."""

import asyncio
from contextlib import nullcontext
from datetime import timedelta
import fcntl
import logging
import os
from pathlib import Path
import signal
import sys

log = logging.getLogger("relativ.overflow")
PROVIDERS = {"free": "local", "premium": "runpod"}
LOCK = Path.home() / ".relativ-overflow.lock"


def slot_lock():
    lock = LOCK.open("a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lock.close()
        raise
    return lock


def resources_ok(proc=Path("/proc"), *, render_only=False):
    """Fail closed on missing metrics. Reserve one core and 1 GiB for downloads."""
    try:
        memory = next(int(line.split()[1]) for line in (proc / "meminfo").read_text().splitlines()
                      if line.startswith("MemAvailable:"))
        required = max(1, int(os.getenv("OVERFLOW_JOB_MIB", "6144")))
        cores = len(os.sched_getaffinity(0))
        load = os.getloadavg()[0]
        if memory < (required + 1024) * 1024 or not 0 <= load <= min(cores * .75, cores - 2):
            return False
        # A render consumes an already downloaded segment. A simultaneous
        # bridge stream should block a new download job, not this GPU handoff.
        if render_only:
            return True
        for table in ("tcp", "tcp6"):
            path = proc / "net" / table
            if table == "tcp6" and not path.exists():
                continue
            for line in path.read_text().splitlines()[1:]:
                fields = line.split()
                if fields[3] == "01" and int(fields[1].split(":")[1], 16) in (8765, 8766):
                    return False
        return True
    except (OSError, ValueError, IndexError, StopIteration, AttributeError):
        return False


def child_env(pool, *, gpu=False):
    env = dict(os.environ, PIPELINE_ROLE=pool, TRANSCRIPTION_PROVIDER=PROVIDERS[pool],
               CUDA_VISIBLE_DEVICES="", FFMPEG_ENCODER="libx264", PIPELINE_CLIP_PARALLELISM="1")
    if gpu:
        env.update(CUDA_VISIBLE_DEVICES="0", FFMPEG_ENCODER="nvenc", JL_YUNET_CUDA="1")
        cuda = Path.cwd() / ".runtime/cuda12/nvidia"
        libs = [str(cuda / name / "lib") for name in ("cublas", "cudnn", "cuda_nvrtc")]
        env["LD_LIBRARY_PATH"] = os.pathsep.join(filter(None, [*libs, env.get("LD_LIBRARY_PATH")]))
    if pool == "free":
        for key in ("RUNPOD_API_KEY", "RUNPOD_WHISPERX_ENDPOINT_ID", "RUNPOD_WHISPER_ENDPOINT_ID", "RUNPOD_ENDPOINT_URL",
                    "RESIDENTIAL_DOWNLOAD_TOKEN", "RESIDENTIAL_DOWNLOAD_URL"):
            env[key] = ""
    else:
        env["RESIDENTIAL_DOWNLOAD_URL"] = "http://127.0.0.1:8765"
    return env


def premium_delay():
    return max(0, int(os.getenv("OVERFLOW_PREMIUM_DELAY_SECONDS", "60")))


async def next_pool():
    from sqlalchemy import and_, or_, select
    from .database.models import TaskModel as Task
    from .services import dispatch

    now = dispatch._now()
    delay = timedelta(seconds=premium_delay())
    ready = or_(
        and_(Task.status == "queued", or_(Task.available_at.is_(None), Task.available_at <= now)),
        and_(Task.status == "processing", Task.lease_until <= now),
    )
    statement = select(Task.worker_pool).where(
        ready, Task.attempts < dispatch.MAX_ATTEMPTS, Task.created_at > dispatch._queue_cutoff(),
        or_(Task.worker_pool == "free",
            and_(Task.worker_pool == "premium", Task.created_at <= now - delay)),
    ).order_by((Task.worker_pool == "premium").desc()).limit(1)
    async with dispatch.db.async_session() as session:
        return await session.scalar(statement)


async def run_one(pool, stopping):
    from . import worker

    if worker.dispatch.role() != pool or os.getenv("TRANSCRIPTION_PROVIDER") != PROVIDERS[pool]:
        raise RuntimeError("Invalid overflow worker configuration")
    worker.select_transcription_provider()
    worker.worker_media._config("startup", source=True)
    if pool == "premium" and not worker.residential_downloader.is_reachable():
        raise RuntimeError("Downloader unavailable")
    if await next_pool() != pool or not resources_ok() or stopping.is_set():
        return
    minimum_age = premium_delay() if pool == "premium" else 0
    claim = await worker.dispatch.claim_next(pool, minimum_age=minimum_age, portable_only=True)
    if claim:
        await worker.execute(claim)


async def serve(lock, stopping):
    while not stopping.is_set():
        try:
            pool = await next_pool() if resources_ok() else None
            if pool and not stopping.is_set():
                from .loq_gpu import spare_slot
                pooled = os.getenv("LOQ_GPU_OVERFLOW") == "1"
                with spare_slot() if pooled else nullcontext() as slot:
                    if not pooled or slot is not None:
                        fds = (lock.fileno(),) if slot is None else (lock.fileno(), slot.fileno())
                        process = await asyncio.create_subprocess_exec(
                            sys.executable, "-m", "backend.overflow", "--one", pool, str(lock.fileno()),
                            env=child_env(pool, gpu=pooled), pass_fds=fds,
                            stdin=asyncio.subprocess.DEVNULL,
                        )
                        if await process.wait():
                            log.warning("%s overflow child failed", pool)
        except Exception as exc:
            log.warning("Overflow poll failed (%s)", type(exc).__name__)
        try:
            await asyncio.wait_for(stopping.wait(), timeout=10)
        except asyncio.TimeoutError:
            pass


async def main(args):
    stopping = asyncio.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        asyncio.get_running_loop().add_signal_handler(sig, stopping.set)
    from .database import session as db

    try:
        if not args:
            with slot_lock() as lock:
                await serve(lock, stopping)
        elif len(args) == 3 and args[0] == "--one" and args[1] in PROVIDERS:
            fd = int(args[2])
            if fd < 3 or not os.path.samestat(os.fstat(fd), LOCK.stat()):
                raise RuntimeError("Missing overflow lock")
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            await run_one(args[1], stopping)
        else:
            raise ValueError("Unexpected overflow arguments")
    finally:
        await db.engine.dispose()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    if os.getenv("LOQ_OVERFLOW_ENABLED") != "1":
        sys.exit(0)
    try:
        asyncio.run(main(sys.argv[1:]))
    except Exception as exc:
        log.error("Overflow stopped (%s)", type(exc).__name__)
        sys.exit(1)
