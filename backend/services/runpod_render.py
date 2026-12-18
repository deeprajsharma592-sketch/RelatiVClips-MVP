"""Optional premium segment transport. Azure owns validation, publication and billing."""
import hashlib
import json
import logging
import os
import re
import shutil
import tempfile
import time
import uuid
from urllib.parse import urlsplit

import httpx

from . import clip_storage, jarvis_render
from .runpod_handler import transfer

log = logging.getLogger(__name__)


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
            response = client.get("status/" + job)
            if response.status_code in (429, 502, 503, 504):
                time.sleep(2)
                continue
            response.raise_for_status()
            body = response.json()
            if body["status"] == "COMPLETED":
                terminal = True
                log.info("Render queue_ms=%s execution_ms=%s", body.get("delayTime"), body.get("executionTime"))
                return body["output"]["sha256"]
            if body["status"] in {"FAILED", "CANCELLED", "TIMED_OUT", "EXPIRED"}:
                terminal = True
                raise RuntimeError("Render failed")
            time.sleep(2)
        raise TimeoutError("Render deadline exceeded")
    finally:
        if not terminal:
            try:
                client.post("cancel/" + job)
            except httpx.HTTPError:
                log.warning("Could not confirm render cancellation")


def remote(video_path, clip, clip_index, video_id, task_id, progress_callback=None):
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
    try:
        with tempfile.TemporaryFile() as request, tempfile.TemporaryFile() as response:
            data = dict(clip=clip, clip_index=clip_index, video_id=video_id, task_id=task_id)
            request.write(json.dumps(data, allow_nan=False).encode() + b"\n")
            with open(video_path, "rb") as src:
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
        for key in (source, result):
            try:
                if not clip_storage._delete_r2_object(cfg, key):
                    log.warning("Staging cleanup pending")
            except Exception:
                log.warning("Staging cleanup failed")


def renderer_for(local, *, selected):
    if not selected:
        return local

    def render(**kwargs):
        if jarvis_render.eligible(kwargs["clip"]):
            try:
                return remote(**kwargs)
            except Exception as exc:
                log.warning("RunPod render unavailable (%s), using local renderer", type(exc).__name__)
        return local(**kwargs)
    return render
