"""Optional premium segment transport. Azure owns validation, publication and billing."""
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from ..utils.config import FFMPEG_PATH, FFPROBE_PATH
from . import clip_storage, jarvis_render
from .runpod_handler import redact, transfer
from .runpod_poll import read_status

log = logging.getLogger(__name__)

TERMINAL_STATUSES = {"FAILED", "CANCELLED", "TIMED_OUT", "EXPIRED"}
ERROR_SNIPPET_CHARS = 300


def enabled(task_id):
    """Choose once per durable job, keeping retries and all clips together."""
    if (not task_id or os.getenv("PIPELINE_ROLE") != "premium"
            or os.getenv("RUNPOD_RENDER_ENABLED") != "1"):
        return False
    if task_id in os.getenv("RUNPOD_RENDER_TASK_IDS", "").split(","):
        return True
    try:
        percent = int(os.getenv("RUNPOD_RENDER_PERCENT", "0"))
    except ValueError:
        return False
    bucket = int.from_bytes(hashlib.sha256(task_id.encode()).digest()[:8], "big") % 100
    return 0 <= percent <= 100 and bucket < percent


def submit(client, payload, timeout=360):
    response = client.post("run", json={"input": payload,
                           "policy": {"executionTimeout": 300000, "ttl": 420000}})
    response.raise_for_status()
    job = response.json()["id"]
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,256}", job):
        raise ValueError("Invalid job ID")
    deadline = time.monotonic() + timeout
    terminal = False
    try:
        while time.monotonic() < deadline:
            response = read_status(
                lambda remaining: client.get("status/" + job, timeout=min(15, remaining)),
                deadline, stage="render", clock=time,
            )
            response.raise_for_status()
            body = response.json()
            status = str(body.get("status") or "UNKNOWN")
            if status == "COMPLETED":
                terminal = True
                output = body.get("output")
                digest = output.get("sha256") if isinstance(output, dict) else None
                if not digest:
                    # The handler reports renderer exceptions without failing the
                    # platform job. Surface its sanitized message instead of
                    # raising a bare KeyError from body["output"]["sha256"].
                    detail = redact(
                        body.get("error") or (output.get("error") if isinstance(output, dict) else None),
                        limit=ERROR_SNIPPET_CHARS,
                    ) or "no error detail"
                    log.error(
                        "RunPod render COMPLETED without media job=%s delay_ms=%s execution_ms=%s error=%s",
                        job, body.get("delayTime"), body.get("executionTime"), detail,
                    )
                    raise RuntimeError(f"RunPod render failed ({job}): {detail}")
                log.info("Render queue_ms=%s execution_ms=%s", body.get("delayTime"), body.get("executionTime"))
                return digest
            if status in TERMINAL_STATUSES:
                terminal = True
                # RunPod's error is the renderer's sanitized message. Log the job
                # and timings so a failure can be traced without the raw body.
                detail = redact(body.get("error"), limit=ERROR_SNIPPET_CHARS) or "no error detail"
                log.error(
                    "RunPod render %s job=%s delay_ms=%s execution_ms=%s error=%s",
                    status, job, body.get("delayTime"), body.get("executionTime"), detail,
                )
                raise RuntimeError(f"RunPod {status} ({job}): {detail}")
            time.sleep(min(2, max(0, deadline - time.monotonic())))
        raise TimeoutError(f"RunPod render deadline exceeded ({job}) after {timeout:g}s")
    finally:
        if not terminal:
            try:
                client.post("cancel/" + job)
            except httpx.HTTPError:
                log.warning("Could not confirm render cancellation")


def _working_copy(video_path):
    """Bound the GPU decode cost without changing the clip timestamps.

    The endpoint runs one child bounded by ``RUNPOD_HANDLER_TIMEOUT``
    (default 285s). A 4K source can exceed that on a long
    clip even when NVENC is available, so upload a 1920-wide working copy.
    The final render is 1080x1920; this preserves the pixels that survive the
    crop while cutting decode and tracking work by roughly 4x.
    """
    try:
        max_width = int(os.getenv("RUNPOD_RENDER_MAX_WIDTH", "1920"))
    except ValueError:
        max_width = 1920
    if max_width <= 0:
        return str(video_path), None
    try:
        probe = subprocess.run(
            [FFPROBE_PATH, "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=width", "-of", "csv=p=0", str(video_path)],
            capture_output=True, text=True, timeout=15,
        )
        width = int((probe.stdout or "0").strip().split(",")[0] or 0)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        width = 0
    if width <= max_width:
        return str(video_path), None

    target = Path(video_path).parent / f"runpod_{uuid.uuid4().hex}.mp4"
    try:
        result = subprocess.run(
            [FFMPEG_PATH, "-y", "-hide_banner", "-loglevel", "error",
             "-i", str(video_path),
             "-vf", f"scale='min({max_width},iw)':-2",
             "-c:v", "libx264", "-preset", "ultrafast", "-crf", "22", "-threads", "2",
             "-c:a", "copy", "-movflags", "+faststart", str(target)],
            capture_output=True, text=True, timeout=300,
        )
        if result.returncode != 0 or not target.exists() or target.stat().st_size <= 1024:
            raise RuntimeError("GPU working copy failed")
    except Exception as exc:
        target.unlink(missing_ok=True)
        log.warning("GPU working copy failed (%s); uploading original", type(exc).__name__)
        return str(video_path), None
    log.info("RunPod working copy %sx -> %spx for %s", width, max_width, Path(video_path).name)
    return str(target), str(target)


def remote(video_path, clip, clip_index, video_id, task_id, progress_callback=None, preflight_fail_fast: bool = False):
    endpoint = os.environ["RUNPOD_RENDER_ENDPOINT_ID"]
    if not re.fullmatch("[A-Za-z0-9_-]+", endpoint) or endpoint in {
            os.getenv("RUNPOD_WHISPERX_ENDPOINT_ID"), os.getenv("RUNPOD_WHISPER_ENDPOINT_ID")}:
        raise ValueError("Dedicated render endpoint required")
    token = os.environ["RUNPOD_API_KEY"]
    try:
        submit_deadline = max(120.0, float(os.getenv("RUNPOD_RENDER_TIMEOUT", "900")))
    except ValueError:
        submit_deadline = 900.0
    cfg = clip_storage._r2_config()
    if not cfg or cfg["public_url"] or urlsplit(cfg["endpoint"]).netloc != os.environ["RENDER_R2_HOST"]:
        raise RuntimeError("Private staging bucket required")
    prefix = "render-stage/" + uuid.uuid4().hex
    source, result = prefix + "/input", prefix + "/output"
    sign = clip_storage._presign_r2_object
    if progress_callback:
        progress_callback("Rendering on RunPod")
    upload_path, cleanup = _working_copy(video_path)
    try:
        with tempfile.TemporaryFile() as request, tempfile.TemporaryFile() as response:
            payload_clip = {**clip, "preflight_fail_fast": True} if preflight_fail_fast else clip
            data = dict(clip=payload_clip, clip_index=clip_index, video_id=video_id, task_id=task_id)
            request.write(json.dumps(data, allow_nan=False).encode() + b"\n")
            with open(upload_path, "rb") as src:
                shutil.copyfileobj(src, request)
            request.seek(0)
            digest = hashlib.file_digest(request, "sha256").hexdigest()
            transfer(sign(source, "PUT", 120), request, upload=True)
            with httpx.Client(base_url=f"https://api.runpod.ai/v2/{endpoint}/", timeout=15,
                              headers={"Authorization": "Bearer " + token}) as client:
                expected = submit(client, {"source": sign(source, "GET", 600),
                                          "result": sign(result, "PUT", 600), "sha256": digest},
                                  timeout=submit_deadline)
            if transfer(sign(result, "GET", 120), response) != expected:
                raise ValueError("Corrupt render")
            return jarvis_render.unpack(response, clip, task_id, clip_index, "RunPod")
    finally:
        if cleanup:
            Path(cleanup).unlink(missing_ok=True)
        for key in (source, result):
            try:
                if not clip_storage._delete_r2_object(cfg, key):
                    log.warning("Staging cleanup pending")
            except Exception:
                log.warning("Staging cleanup failed")


def _allow_local_fallback():
    """Emergency escape hatch only. Production must render on the GPU."""
    return os.getenv("RUNPOD_RENDER_ALLOW_LOCAL_FALLBACK", "").strip().lower() in {
        "1", "true", "yes", "on",
    }


def renderer_for(local, *, selected):
    if not selected:
        return local

    def render(**kwargs):
        # Library media and preframed clips are not accepted by the GPU image;
        # they keep their existing local path. Every normal premium YouTube
        # clip is eligible and must not silently fall back to Azure CPU.
        if not jarvis_render.eligible(kwargs["clip"]):
            return local(**kwargs)
        try:
            return remote(**kwargs)
        except Exception as exc:
            detail = redact(f"{type(exc).__name__}: {exc}", limit=ERROR_SNIPPET_CHARS)
            # The Jarvis wrapper is GPU-only when RunPod owns the route, so a
            # RunPod outage can use the fallback GPU without touching Azure CPU.
            if getattr(local, "via_gpu", False):
                log.warning("RunPod render unavailable (%s); trying the fallback GPU", detail)
                try:
                    return local(**kwargs)
                except Exception as fallback_exc:
                    fallback_detail = redact(
                        f"{type(fallback_exc).__name__}: {fallback_exc}", limit=ERROR_SNIPPET_CHARS
                    )
                    log.error("Fallback GPU render failed (%s)", fallback_detail)
                    raise RuntimeError(
                        "GPU_RENDER_UNAVAILABLE: RunPod and fallback GPU failed"
                    ) from fallback_exc
            if _allow_local_fallback():
                log.warning("RunPod render unavailable (%s), using local renderer", detail)
                return local(**kwargs)
            log.error("RunPod render failed (%s); refusing local CPU fallback", detail)
            raise RuntimeError("GPU_RENDER_UNAVAILABLE: RunPod render failed") from exc
    return render
