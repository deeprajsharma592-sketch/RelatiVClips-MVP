"""One opportunistic LOQ slot shared by SSH renders and queue overflow."""
from contextlib import contextmanager
import fcntl
from pathlib import Path
import subprocess

from .overflow import resources_ok


def gpu_available():
    # Leave capacity for the dedicated Free worker. Missing telemetry fails closed.
    try:
        result = subprocess.run(
            ["nvidia-smi", "--id=0", "--query-gpu=memory.free,utilization.gpu",
             "--format=csv,noheader,nounits"],
            check=True, capture_output=True, text=True, timeout=3,
        )
        free_mib, usage = map(int, result.stdout.strip().split(","))
        return free_mib >= 5120 and 0 <= usage < 60
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


@contextmanager
def spare_slot(*, render_only=False):
    with (Path.home() / ".relativ-spare-gpu.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield None
            return
        available = resources_ok(render_only=True) if render_only else resources_ok()
        yield lock if available and gpu_available() else None


if __name__ == "__main__":
    from .services.jarvis_render import serve

    with spare_slot(render_only=True) as slot:
        if slot is None:
            raise SystemExit(75)
        serve()
