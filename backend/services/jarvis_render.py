"""Authenticated SSH transport for selected YouTube segments only."""
from contextlib import contextmanager
import json
import logging
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

log = logging.getLogger(__name__)


def _unavailable_or_stale(root: Path) -> bool:
    if (root / "exhausted").exists() or (root / "unavailable").exists():
        return True
    hb = root / "heartbeat"
    stale_after = int(os.getenv("JL_HEARTBEAT_STALE_SECONDS", "60"))
    if hb.exists() and time.time() - hb.stat().st_mtime > stale_after:
        return True
    return False


def acquire(*, through_publication=True):
    """Opt in only on a worker sharing the controller's local filesystem."""
    if os.getenv("JL_RENDER_ENABLED") != "1":
        return None
    try:
        import fcntl
        root = Path(os.environ["JL_CONTROL_DIR"])
        stale_after = int(os.getenv("JL_HEARTBEAT_STALE_SECONDS", "60"))
        if time.time() - (root / "heartbeat").stat().st_mtime > stale_after or _unavailable_or_stale(root):
            return None
        lease = (root / "jobs").open("a")
        fcntl.flock(lease, fcntl.LOCK_SH)
        if through_publication and os.getenv("RELATIV_JOB_DIR"):
            # One subprocess per durable job. Keep the lock through async R2
            # publication, even if the batch times out while threads drain.
            import atexit
            atexit.register(os.close, os.dup(lease.fileno()))
        return lease
    except (OSError, KeyError, ImportError):
        log.warning("Economy controller unavailable, using local renderer")
        return None


def with_warmup(pipeline, **kwargs):
    """Overlap a cold L4 resume with scouting on short Premium batches."""
    options = kwargs.get("creative_options") or {}
    lease = None
    # Long selections already overlap the resume with segment preparation.
    if (os.getenv("PIPELINE_ROLE") == "premium" and not options.get("library_media")
            and 0 < float(kwargs.get("video_duration_s") or 0) <= 600
            and os.getenv("JL_EARLY_WARMUP", "1") == "1"):
        lease = acquire(through_publication=False)
    try:
        if lease is not None:
            kwargs["gpu_lease"] = lease
        return pipeline(**kwargs)
    finally:
        if lease is not None:
            lease.close()


def eligible(clip):
    return not (clip.get("creative_options") or {}).get("library_media") and not clip.get("framed_video_path")


def _copy_exact(source, output, size):
    if not 0 < size <= 2**31:
        raise ValueError("Invalid media size")
    while size:
        chunk = source.read(min(size, 1024 * 1024))
        if not chunk:
            raise EOFError("Incomplete media")
        output.write(chunk)
        size -= len(chunk)


@contextmanager
def _slot(root, timeout=None):
    """Bound concurrent renders across all Azure job processes."""
    import fcntl
    from .pipeline_metrics import timed

    if timeout is None:
        timeout = int(os.getenv("JL_READY_TIMEOUT_SECONDS", "150"))
    if timeout is None:
        timeout = max(30, int(os.getenv("JL_GPU_WAIT_SECONDS", "180")))
    deadline = time.monotonic() + timeout
    with timed("gpu_wait"):
        while True:
            if (root / "ready").exists():
                for index in range(3):
                    slot = (root / f"slot-{index}").open("a")
                    try:
                        fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        slot.close()
                        continue
                    break
                else:
                    slot = None
                if slot is not None:
                    break
            if time.monotonic() >= deadline or _unavailable_or_stale(root):
                raise TimeoutError("GPU unavailable")
            time.sleep(0.25)
    with slot, timed("gpu_transfer_render"):
        yield


def _fallback_host() -> str:
    return os.getenv("JL_FALLBACK_RENDER_HOST", "").strip()


@contextmanager
def _fallback_slot(*, opportunistic=False, timeout=None):
    import fcntl
    from .pipeline_metrics import timed
    from ..utils.config import TEMP_DIR

    root = Path(os.getenv("JL_CONTROL_DIR") or TEMP_DIR)
    lock_path = root / "fallback-gpu.lock"
    if timeout is None:
        try:
            timeout = max(1.0, float(os.getenv("JL_FALLBACK_WAIT_SECONDS", "180")))
        except ValueError:
            timeout = 180.0
    with lock_path.open("a") as lock:
        if opportunistic:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        else:
            deadline = time.monotonic() + float(timeout)
            while True:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise TimeoutError("Fallback GPU slot busy")
                    time.sleep(0.25)
        with timed("gpu_transfer_render"):
            yield


def _remote(lease, **kwargs):
    # A batch timeout may leave a thread draining. Keep only real GPU
    # operations protected once the orchestrator releases its warm-up lock.
    import fcntl
    with Path(lease.name).open("a") as active:
        fcntl.flock(active, fcntl.LOCK_SH)
        with _slot(Path(lease.name).parent):
            return _transfer(**kwargs)


def _fallback_remote(ssh_host: str, *, opportunistic=False, **kwargs):
    with _fallback_slot(opportunistic=opportunistic):
        return _transfer(ssh_host=ssh_host, **kwargs)


def _transfer(video_path, clip, clip_index, video_id, task_id, progress_callback=None, ssh_host: str = "relativ-gpu", preflight_fail_fast: bool = False):
    from ..utils.config import OUTPUTS_DIR
    is_fallback = ssh_host != "relativ-gpu"
    if progress_callback:
        progress_callback("Rendering on LOQ GPU" if is_fallback else "Rendering on JarvisLabs")
    payload_clip = {**clip, "preflight_fail_fast": True} if preflight_fail_fast else clip
    payload = dict(clip=payload_clip, clip_index=clip_index, video_id=video_id, task_id=task_id)
    from . import loq_segments
    from .pipeline_metrics import timed, record_ms
    label = "loq" if is_fallback else "l4"
    if is_fallback and os.getenv("JL_POOL_LOQ") == "1":
        payload["slice_sha256"] = loq_segments.digest(video_path)
    with tempfile.TemporaryFile() as request, tempfile.TemporaryFile() as response:
        request.write(json.dumps(payload, allow_nan=False).encode() + b"\n")
        if "slice_sha256" not in payload:
            with open(video_path, "rb") as src:
                shutil.copyfileobj(src, request)
        request.seek(0)
        command = ["ssh", "-T", "-oBatchMode=yes", "-oStrictHostKeyChecking=yes",
                   "-oConnectTimeout=5", ssh_host, "render"]
        attempts = (2 if "slice_sha256" in payload else 1) if is_fallback else 6
        started = time.monotonic()
        try:
            total_budget = max(30.0, float(os.getenv("JL_TRANSFER_TIMEOUT_SECONDS", "480")))
        except ValueError:
            total_budget = 480.0
        transfer_deadline = started + total_budget
        for attempt in range(attempts):
            remaining = transfer_deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(f"GPU transfer timed out after {total_budget:g}s")
            request.seek(0)
            response.seek(0)
            response.truncate()
            with timed(label + "_roundtrip"):
                result = subprocess.run(command, stdin=request, stdout=response, timeout=remaining)
            if result.returncode == loq_segments.CACHE_MISS and "slice_sha256" in payload:
                # Expired or absent slice. Retry the ordinary inline protocol once.
                payload.pop("slice_sha256")
                request.seek(0)
                request.truncate()
                request.write(json.dumps(payload, allow_nan=False).encode() + b"\n")
                with open(video_path, "rb") as src:
                    shutil.copyfileobj(src, request)
                continue
            if is_fallback:
                result.check_returncode()
                break
            if result.returncode != 255 or response.tell() or attempt == attempts - 1:
                result.check_returncode()
                break
            time.sleep(3)
        response.seek(0)
        header = json.loads(response.readline(8 * 1024 * 1024))
        if "render_ms" in header:
            elapsed_ms = (time.monotonic() - started) * 1000
            record_ms(label + "_render", header["render_ms"])
            record_ms(label + "_transport_setup", max(0, elapsed_ms - header["render_ms"]))
            log.info("task=%s clip=%s pool=%s reuse=%s request_bytes=%d response_bytes=%d",
                     task_id, clip_index, label, "slice_sha256" in payload,
                     os.fstat(request.fileno()).st_size, os.fstat(response.fileno()).st_size)
            label = "LOQ GPU" if is_fallback else "JarvisLabs"
            log.info("%s task=%s clip=%s render_ms=%s", label, task_id, clip_index, header["render_ms"])
        out = header["result"]
        if out.get("preflight_aborted"):
            return out
        ident = out["clip_id"]
        if not re.fullmatch(r"[A-Za-z0-9_-]+", ident):
            raise ValueError("Invalid clip identifier")
        for suffix, key in [(".mp4", "video"), ("_thumb.jpg", "thumb")]:
            if key == "thumb" and not header[key]:
                continue
            path = OUTPUTS_DIR / (ident + suffix)
            partial = path.with_name(path.name + ".part")
            try:
                with partial.open("wb") as dst:
                    _copy_exact(response, dst, header[key])
                partial.replace(path)
            finally:
                partial.unlink(missing_ok=True)
        out["file_path"] = str(OUTPUTS_DIR / (ident + ".mp4"))
        clip.update(header["captions"])
        return out


def unpack(response, clip, task_id, clip_index, provider):
    """Read a render response (JSON header line + media) into OUTPUTS_DIR."""
    from ..utils.config import OUTPUTS_DIR

    response.seek(0)
    header = json.loads(response.readline(8 * 1024 * 1024))
    if "render_ms" in header:
        log.info("%s task=%s clip=%s render_ms=%s", provider, task_id, clip_index, header["render_ms"])
    out = header["result"]
    if out.get("preflight_aborted"):
        return out
    qa = out.get("framing_qa")
    metrics = qa.get("render_metrics") if isinstance(qa, dict) else None
    if isinstance(metrics, dict):
        timings = metrics.get("stage_ms")
        if isinstance(timings, dict):
            stages = {k: timings[k] for k in ("normalize", "tracking", "composition", "audit")
                      if type(timings.get(k)) is int}
            path_name = metrics.get("path")
            encoder = metrics.get("encoder")
            log.info("%s task=%s clip=%s path=%s encoder=%s stage_ms=%s",
                     provider, task_id, clip_index,
                     path_name if path_name in ("opencv", "ffmpeg_fit_blur", "ffmpeg_static_crop") else "unknown",
                     encoder if encoder in ("h264_nvenc", "libx264", "h264_videotoolbox") else "unknown",
                     stages)
    ident = out["clip_id"]
    if not re.fullmatch(r"[A-Za-z0-9_-]+", ident):
        raise ValueError("Invalid clip identifier")
    for suffix, key in [(".mp4", "video"), ("_thumb.jpg", "thumb")]:
        if key == "thumb" and not header[key]:
            continue
        path = OUTPUTS_DIR / (ident + suffix)
        partial = path.with_name(path.name + ".part")
        try:
            with partial.open("wb") as dst:
                _copy_exact(response, dst, header[key])
            partial.replace(path)
        finally:
            partial.unlink(missing_ok=True)
    out["file_path"] = str(OUTPUTS_DIR / (ident + ".mp4"))
    clip.update(header["captions"])
    return out


def renderer_for(lease, local, *, gpu_only=False):
    fallback_host = _fallback_host()
    if lease is None and not fallback_host:
        return local

    def render(**kwargs):
        if not eligible(kwargs["clip"]):
            return local(**kwargs)
        # Offer the first ready segment to spare LOQ while L4 wakes.
        # Nonblocking admission preserves capacity for the free worker.
        cold = (lease is not None and hasattr(lease, "name")
                and not (Path(lease.name).parent / "ready").exists())
        prefer_loq = (lease is not None and fallback_host and os.getenv("JL_POOL_LOQ") == "1"
                      and (cold or kwargs["clip_index"] % 2 == 0))
        if prefer_loq:
            try:
                return _fallback_remote(fallback_host, opportunistic=True, **kwargs)
            except Exception as exc:
                log.info("LOQ slot unavailable (%s), using JarvisLabs", type(exc).__name__)
        if lease is not None:
            try:
                return _remote(lease, **kwargs)
            except Exception as exc:
                log.warning(
                    "JarvisLabs GPU render unavailable (%s: %s), falling back",
                    type(exc).__name__,
                    str(exc)[:200],
                )
        if fallback_host and not prefer_loq:
            try:
                return _fallback_remote(fallback_host, **kwargs)
            except Exception as exc:
                log.warning(
                    "Fallback GPU render unavailable (%s: %s), retrying locally",
                    type(exc).__name__,
                    str(exc)[:200],
                )
        if gpu_only:
            raise RuntimeError("GPU_RENDER_UNAVAILABLE: GPU renderer failed")
        return local(**kwargs)
    render.via_gpu = True
    return render


def serve():
    """Forced SSH command. Keep library and FFmpeg output off the wire."""
    wire = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)
    data = json.loads(sys.stdin.buffer.readline(8 * 1024 * 1024))
    for key in ("video_id", "task_id"):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,150}", data[key]):
            raise ValueError("Invalid job identifier")
    clip = data["clip"]
    if not eligible(clip) or not isinstance(data["clip_index"], int):
        raise ValueError("Unsupported clip")
    with tempfile.TemporaryDirectory() as directory:
        os.environ.update(RELATIV_JOB_DIR=directory, APP_ENV="production", PIPELINE_ROLE="premium", HYPERFRAMES_ENABLED="0")
        src = Path(directory) / "segment.mp4"
        if "slice_sha256" in data:
            from . import loq_segments
            if not loq_segments.reuse(data["slice_sha256"], src):
                raise SystemExit(loq_segments.CACHE_MISS)
        else:
            with src.open("wb") as dst:
                shutil.copyfileobj(sys.stdin.buffer, dst)
        # Each parallel clip runs in its own process. Avoid giving each
        # YuNet CPU fallback every core on the host.
        import cv2
        cv2.setNumThreads(max(1, int(os.getenv("JL_OPENCV_THREADS", "2"))))
        from ..pipeline.renderer import render_clip
        clip["video_path"] = str(src)
        clip.pop("audio_path", None)
        started = time.monotonic()
        out = render_clip(
            str(src),
            clip,
            data["clip_index"],
            data["video_id"],
            data["task_id"],
            preflight_fail_fast=bool(clip.get("preflight_fail_fast", False)),
        )
        render_ms = round((time.monotonic() - started) * 1000)
        captions = {k: clip[k] for k in ("caption_words", "caption_style", "caption_layout", "subject_track") if k in clip}
        if out.get("preflight_aborted"):
            header = dict(result=out, render_ms=render_ms, video=0, thumb=0, captions=captions)
            wire.write(json.dumps(header, allow_nan=False).encode() + b"\n")
            wire.close()
            return
        video = Path(out.pop("file_path"))
        thumb = video.with_name(video.stem + "_thumb.jpg")
        out.pop("framed_video_path", None)
        header = dict(result=out, render_ms=render_ms, video=video.stat().st_size, thumb=thumb.stat().st_size if thumb.exists() else 0,
                      captions=captions)
        wire.write(json.dumps(header, allow_nan=False).encode() + b"\n")
        for path in (video, thumb):
            if path.exists():
                with path.open("rb") as src_file:
                    shutil.copyfileobj(src_file, wire)
        wire.close()


if __name__ == "__main__":
    serve()
