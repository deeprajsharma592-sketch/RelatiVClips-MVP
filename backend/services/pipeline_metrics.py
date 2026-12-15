"""Per-render process timings. Parallel intervals count only once per stage."""

from contextlib import contextmanager
import math
import os
from pathlib import Path
import shutil
import subprocess
from threading import Lock
from time import monotonic


_lock = Lock()
_totals = {}
_active = {}
_enabled = False


def start():
    global _enabled
    with _lock:
        _totals.clear()
        _active.clear()
        _enabled = True


def record_ms(stage, value):
    if not _enabled or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        return
    with _lock:
        _totals[stage] = _totals.get(stage, 0) + value


@contextmanager
def timed(stage):
    if not _enabled:
        yield
        return
    with _lock:
        count, since = _active.get(stage, (0, monotonic()))
        _active[stage] = (count + 1, since)
    try:
        yield
    finally:
        with _lock:
            count, since = _active[stage]
            if count == 1:
                del _active[stage]
                _totals[stage] = _totals.get(stage, 0) + (monotonic() - since) * 1000
            else:
                _active[stage] = (count - 1, since)


def snapshot():
    with _lock:
        return [{"stage": stage, "duration_ms": round(value)} for stage, value in _totals.items()]


def resources():
    """Best-effort Linux worker diagnostics, never required for delivery."""
    usage = {}
    try:
        import resource
        for label, who in (("process", resource.RUSAGE_SELF), ("children", resource.RUSAGE_CHILDREN)):
            stats = resource.getrusage(who)
            usage[label + "_cpu_s"] = round(stats.ru_utime + stats.ru_stime, 2)
            usage[label + "_max_rss"] = stats.ru_maxrss
        usage["host_load_1m"] = os.getloadavg()[0]
        if Path("/sys/fs/cgroup/cpu.stat").is_file():
            for line in Path("/sys/fs/cgroup/cpu.stat").read_text().splitlines():
                key, value = line.split()
                if key in {"nr_throttled", "throttled_usec"}:
                    usage["cgroup_" + key] = int(value)
        if shutil.which("nvidia-smi"):
            result = subprocess.run(
                ["nvidia-smi", "--query-gpu=utilization.gpu,memory.used", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=2,
            )
            usage["gpu_available"] = result.returncode == 0
            if result.returncode == 0:
                utilization, memory = map(int, result.stdout.splitlines()[0].split(","))
                usage.update(gpu_percent=utilization, gpu_memory_mib=memory)
    except (ImportError, OSError, ValueError, IndexError, subprocess.SubprocessError):
        pass
    return usage
