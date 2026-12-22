"""One isolated renderer process per clip. Only temporary object URLs cross the API."""
import hashlib
import logging
import os
import re
import signal
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

import requests

log = logging.getLogger(__name__)

# The endpoint asks RunPod for a 300s execution budget. Keep the child below
# that so a stuck render is reported as a renderer failure instead of the whole
# job being reaped by the platform with no diagnostic.
DEFAULT_HANDLER_TIMEOUT = 285
MIN_HANDLER_TIMEOUT = 30
MAX_HANDLER_TIMEOUT = 3600

STDERR_TAIL_BYTES = 4096
ERROR_SNIPPET_CHARS = 300

_URL_QUERY_RE = re.compile(r"(https?://[^\s\"'<>?]+)\?[^\s\"'<>]*", re.IGNORECASE)
_AMZ_QUERY_RE = re.compile(r"(?i)\b(x-amz-[a-z0-9-]+)=[^\s&\"'<>]*")
_AUTH_HEADER_RE = re.compile(
    r"(?i)\b((?:authorization|proxy-authorization|x-api-key|api[_-]?key)\s*[:=]\s*)(?:bearer\s+)?\S+"
)
_BEARER_RE = re.compile(r"(?i)\b(bearer\s+)[A-Za-z0-9._~+/=-]{6,}")


def redact(text, limit=ERROR_SNIPPET_CHARS):
    """Drop signed-URL query strings, tokens and headers, then bound the length.

    Signatures and tokens are only useful to the holder, so the transport never
    copies them into logs, RunPod status or exception text.
    """
    if not text:
        return ""
    cleaned = str(text)
    cleaned = _URL_QUERY_RE.sub(r"\1?<redacted>", cleaned)
    cleaned = _AUTH_HEADER_RE.sub(r"\1<redacted>", cleaned)
    cleaned = _BEARER_RE.sub(r"\1<redacted>", cleaned)
    cleaned = _AMZ_QUERY_RE.sub(r"\1=<redacted>", cleaned)
    cleaned = " ".join(cleaned.split())
    if limit and len(cleaned) > limit:
        cleaned = cleaned[:limit].rstrip() + "..."
    return cleaned


def handler_timeout():
    """Seconds to wait for the child renderer before killing its process group."""
    raw = (os.getenv("RUNPOD_HANDLER_TIMEOUT") or "").strip()
    if not raw:
        return DEFAULT_HANDLER_TIMEOUT
    try:
        value = int(float(raw))
    except (TypeError, ValueError):
        return DEFAULT_HANDLER_TIMEOUT
    return max(MIN_HANDLER_TIMEOUT, min(MAX_HANDLER_TIMEOUT, value))


def _stderr_tail(file):
    """Bounded, sanitized tail of the child's stderr."""
    if file is None:
        return ""
    try:
        file.seek(0, os.SEEK_END)
        size = file.tell()
        file.seek(max(0, size - STDERR_TAIL_BYTES))
        raw = file.read(STDERR_TAIL_BYTES)
    except (OSError, ValueError):
        return ""
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", "replace")
    return redact(raw, limit=ERROR_SNIPPET_CHARS)


def _detail(stderr_tail):
    return f"; stderr: {stderr_tail}" if stderr_tail else ""


def transfer(url, file, *, upload=False):
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or parsed.netloc != os.environ["RENDER_R2_HOST"]
            or not re.fullmatch(r"[a-z0-9.-]+\.r2\.cloudflarestorage\.com", parsed.netloc)
            or not re.fullmatch(r"/[a-z0-9.-]+/render-stage/[a-f0-9]{32}/(input|output)", parsed.path)
            or "X-Amz-Signature=" not in parsed.query):
        raise ValueError("Invalid staging URL")
    file.seek(0)
    if upload:
        with requests.put(url, data=file, timeout=60, allow_redirects=False) as r:
            if r.status_code != 200:
                raise RuntimeError("Upload failed")
        return
    digest = hashlib.sha256()
    with requests.get(url, stream=True, timeout=60, allow_redirects=False) as r:
        if r.status_code != 200:
            raise RuntimeError("Download failed")
        for block in r.iter_content(1024 * 1024):
            if file.tell() + len(block) > 2**31:
                raise ValueError("Oversized render payload")
            digest.update(block)
            file.write(block)
    file.seek(0)
    return digest.hexdigest()


def handler(job):
    try:
        data = job["input"]
        timeout_s = handler_timeout()
        with tempfile.TemporaryFile() as src, tempfile.TemporaryFile() as dst, \
                tempfile.TemporaryFile() as err:
            if transfer(data["source"], src) != data["sha256"]:
                raise ValueError("Corrupt source")
            with subprocess.Popen(
                [sys.executable, "-m", "backend.services.jarvis_render"],
                stdin=src, stdout=dst, stderr=err, start_new_session=True,
                env={k: v for k, v in os.environ.items() if not k.startswith("RUNPOD_")},
            ) as child:
                try:
                    exit_code = child.wait(timeout=timeout_s)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(child.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    try:
                        child.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        pass
                    raise RuntimeError(
                        f"Renderer timed out after {timeout_s}s{_detail(_stderr_tail(err))}"
                    ) from None
                if exit_code:
                    raise RuntimeError(
                        f"Renderer exited with code {exit_code}{_detail(_stderr_tail(err))}"
                    )
            dst.seek(0)
            digest = hashlib.file_digest(dst, "sha256").hexdigest()
            transfer(data["result"], dst, upload=True)
            return {"sha256": digest}
    except Exception as exc:
        # Never include raw exception text: it can carry signed staging URLs or
        # provider tokens. A sanitized snippet is the only way the worker can
        # learn what failed inside jarvis_render.serve().
        detail = redact(str(exc))
        name = type(exc).__name__
        log.error("RunPod render handler failed: %s: %s", name, detail or "-")
        return {"error": f"{name}: {detail}" if detail else name}


if __name__ == "__main__":
    import runpod
    runpod.serverless.start({"handler": handler})
