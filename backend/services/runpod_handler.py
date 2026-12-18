"""One isolated renderer process per clip. Only temporary object URLs cross the API."""
import hashlib
import os
import re
import signal
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

import requests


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
        with tempfile.TemporaryFile() as src, tempfile.TemporaryFile() as dst:
            if transfer(data["source"], src) != data["sha256"]:
                raise ValueError("Corrupt source")
            with subprocess.Popen(
                [sys.executable, "-m", "backend.services.jarvis_render"],
                stdin=src, stdout=dst, start_new_session=True,
                env={k: v for k, v in os.environ.items() if not k.startswith("RUNPOD_")},
            ) as child:
                try:
                    if child.wait(timeout=240):
                        raise RuntimeError("Renderer failed")
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(child.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    raise
            dst.seek(0)
            digest = hashlib.file_digest(dst, "sha256").hexdigest()
            transfer(data["result"], dst, upload=True)
            return {"sha256": digest}
    except Exception as exc:
        # Never include exception text containing signed URLs.
        return {"error": type(exc).__name__}


if __name__ == "__main__":
    import runpod
    runpod.serverless.start({"handler": handler})
