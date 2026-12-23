"""Recover transient reads of a submitted job without replaying the paid POST."""
import logging
import os
from pathlib import Path
import time
import uuid

import httpx

log = logging.getLogger(__name__)
TRANSIENT = frozenset({408, 429, 500, 502, 503, 504})
DELAYS = (1, 2, 4, 8, 16)


def read_status(get, deadline, *, stage, clock=time):
    """Retry one status GET within the caller's original monotonic deadline."""
    marker = None
    try:
        for attempt in range(len(DELAYS) + 1):
            remaining = deadline - clock.monotonic()
            if remaining <= 0:
                break
            retry_after = 0
            try:
                response = get(remaining)
                if response.status_code not in TRANSIENT:
                    if attempt:
                        log.info("RunPod %s status reachable after %d retries", stage, attempt)
                    return response
                reason = response.status_code
                hint = response.headers.get("Retry-After", "")
                if hint.isascii() and hint.isdigit() and len(hint) <= 9:
                    retry_after = int(hint)
            except httpx.TransportError as exc:
                reason = type(exc).__name__
            if attempt == len(DELAYS):
                log.warning("RunPod %s status retries exhausted (%s)", stage, reason)
                raise RuntimeError(f"RunPod {stage} status temporarily unavailable") from None
            delay = max(DELAYS[attempt], retry_after)
            remaining = deadline - clock.monotonic()
            if remaining <= 0 or retry_after >= remaining:
                break
            log.warning("RunPod %s status unavailable (%s), retry %d in %ds",
                        stage, reason, attempt + 1, delay)
            if marker is None and stage == "transcription" and os.getenv("RELATIV_JOB_DIR"):
                # The supervisor only reads the filename. Concurrent clips have independent markers.
                marker = Path(os.environ["RELATIV_JOB_DIR"]) / ("recover-transcription-" + uuid.uuid4().hex)
                try:
                    marker.touch()
                except OSError:
                    marker = None
            clock.sleep(min(delay, remaining))
        raise TimeoutError(f"RunPod {stage} status deadline exceeded")
    finally:
        if marker is not None:
            try:
                marker.unlink(missing_ok=True)
            except OSError:
                pass
