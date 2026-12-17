"""Single-host Economy controller. Only this process gets the Compute API key."""
from datetime import datetime
from decimal import Decimal
import fcntl
from ipaddress import IPv4Address
import json
import logging
import os
from pathlib import Path
import socket
import threading
import time

log = logging.getLogger(__name__)


# Fixed launch allocation. Neither a restart nor a top-up resets it.
CAP_INR = 4000
PILOT_INR = min(2000, CAP_INR)
BUFFER_INR = 100
GRANT_FLOOR = 10044 - PILOT_INR + BUFFER_INR
MAX_RATE = Decimal("41.31")
MAX_SECONDS = int((PILOT_INR - BUFFER_INR) * 3600 / MAX_RATE)
EXPIRES = datetime.fromisoformat("2027-01-01T00:00:00+05:30").timestamp()


class LaunchBudget:
    def __init__(self, account):
        self.account = account
        self.next_check = 0
        self.allowed = False
        self.unavailable_reason = None

    def check(self, now, *, starting=False):
        if now >= EXPIRES:
            self.unavailable_reason = "budget"
            return False
        if now >= self.next_check or (starting and self.allowed):
            self.allowed = False
            self.unavailable_reason = None
            self.next_check = now + 30
            try:
                if starting:
                    if self.account.currency() != "INR":
                        self.unavailable_reason = "budget"
                        return False
                    offers = list(self.account.gpu_availability() or [])
                    matching = [
                        g for g in offers
                        if g.gpu_type == "L4" and g.region == "india-noida-01"
                        and g.workload_type == "vm"
                        and 0 < Decimal(str(g.price_per_hour)) <= MAX_RATE
                    ]
                    if not matching:
                        self.unavailable_reason = "budget"
                        return False
                    if not any(int(getattr(g, "num_free_devices", 1) or 0) > 0 for g in matching):
                        self.unavailable_reason = "capacity"
                        return False
                self.allowed = self.account.balance().grants > GRANT_FLOOR
                if not self.allowed:
                    self.unavailable_reason = "budget"
            except Exception as exc:
                self.unavailable_reason = "capacity"
                log.error("Grant verification unavailable: %s", type(exc).__name__)
        return self.allowed


class Controller:
    def __init__(self, root, instances, machine_id, limit, *, can_resume=None, budget=None, check_ssh=False):
        self.can_resume = can_resume
        self.root = root
        self.instances = instances
        self.machine_id = machine_id
        self.budget = budget
        self.check_ssh = check_ssh
        self.limit = min(limit, MAX_SECONDS)
        if limit <= 0 or machine_id <= 0:
            raise ValueError("A positive instance ID and runtime allowance are required")
        self.idle_pause = max(0, min(600, int(os.getenv("JL_IDLE_PAUSE_SECONDS", "45"))))
        self.idle = None
        self._busy_periods = 0
        self._was_busy = False
        self._resume_backoff_until = 0.0
        self.ledger = root / "runtime.json"
        self.ready = root / "ready"
        self.ready.unlink(missing_ok=True)
        self.unavailable = root / "unavailable"
        self.unavailable.unlink(missing_ok=True)
        self.state = json.loads(self.ledger.read_text()) if self.ledger.exists() else {
            "machine": machine_id, "spent": 0, "started": None,
        }
        if self.state["machine"] != machine_id:
            raise ValueError("Compute ledger belongs to a different machine")

        self.machine_id = self.state.get("current", machine_id)

    def save(self):
        tmp = self.ledger.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state))
        tmp.replace(self.ledger)

    def tick(self, now):
        # Workers hold shared locks through warm-up and active GPU operations.
        # The OS releases it even when a job child is killed.
        with (self.root / "jobs").open("a") as jobs:
            try:
                fcntl.flock(jobs, fcntl.LOCK_EX | fcntl.LOCK_NB)
                busy = False
            except BlockingIOError:
                busy = True
            if busy and not self._was_busy:
                self._busy_periods += 1
            self._was_busy = busy
            if busy:
                self.idle = None
            elif self.idle is None:
                self.idle = now
            started = self.state["started"]
            spent = self.state["spent"] + (max(0, now - started) if started is not None else 0)
            exhausted = self.root / "exhausted"
            stop = spent >= self.limit
            if self.budget and now >= int(os.getenv("JL_PILOT_END", str(int(EXPIRES)))):
                stop = True
            if self.budget and not stop:
                if now >= EXPIRES:
                    stop = True
                elif started is not None or busy:
                    stop = not self.budget.check(now, starting=started is None)
                elif exhausted.exists():
                    stop = not self.budget.check(now)
            if stop:
                capacity_only = (
                    self.budget is not None
                    and getattr(self.budget, "unavailable_reason", None) == "capacity"
                    and started is None
                    and not (
                        spent >= self.limit
                        or now >= int(os.getenv("JL_PILOT_END", str(int(EXPIRES))))
                        or now >= EXPIRES
                    )
                )
                if capacity_only:
                    self.unavailable.touch()
                    exhausted.unlink(missing_ok=True)
                    self.ready.unlink(missing_ok=True)
                    return
                exhausted.touch()
                self.unavailable.unlink(missing_ok=True)
                if self.budget:
                    self.ready.unlink(missing_ok=True)
                    if started is None:
                        return
                    # The budget takes precedence over the idle grace period.
                    busy = False
                    self.idle = now - self.idle_pause
                elif busy:
                    return
            else:
                exhausted.unlink(missing_ok=True)
                if not busy or now >= self._resume_backoff_until:
                    self.unavailable.unlink(missing_ok=True)
            if started is None and (not busy or spent >= self.limit):
                return
            if started is None and busy and now < self._resume_backoff_until:
                self.unavailable.touch()
                self.ready.unlink(missing_ok=True)
                return
            # Keep the configured timeout as a ceiling. After one isolated
            # batch, avoid billing the full launch grace. A burst earns more.
            grace = self.idle_pause
            if self._busy_periods in (1, 2):
                grace = min(grace, 90 * self._busy_periods)
            if started is not None and (busy or now - self.idle < grace) and self.ready.exists():
                return
            if started is not None and not busy and now - self.idle < grace:
                return
            # Do not hold the exclusive job lock during long provider operations.
            if not busy:
                self.ready.unlink(missing_ok=True)
                fcntl.flock(jobs, fcntl.LOCK_UN)
            try:
                instance = self.instances.get(self.machine_id)
            except Exception:
                # Resume can replace the ID before the SDK returns (or while paused).
                # Recover only for this already-owned, uniquely named L4 VM.
                if not self.state.get("name"):
                    raise
                matches = [vm for vm in self.instances.list()
                           if vm.name == self.state["name"] and vm.template == "vm"
                           and vm.gpu_type == "L4" and vm.region == "india-noida-01"]
                if len(matches) != 1:
                    raise
                instance, = matches
                self.machine_id = instance.machine_id
                self.state["current"] = self.machine_id
                self.save()
            if self.state.get("name") and self.state["name"] != instance.name:
                raise ValueError("VM identity changed")
            status = instance.status
            if started is None:
                if self.budget and instance.region != "india-noida-01":
                    raise ValueError("Unpriced GPU region")
                if instance.num_gpus != 1 or (instance.gpu_type or "").upper() not in {"L4", "NVIDIA L4"}:
                    raise ValueError("Expected one dedicated NVIDIA L4")
                if status != "Paused":
                    log.warning("Refusing to take over an unmanaged instance")
                    return
                if self.can_resume is not None and not self.can_resume():
                    raise RuntimeError("Compute grant reserve reached")
                self.state["name"] = instance.name
                self.state["started"] = now
                self.save()
                try:
                    resumed = self.instances.resume(self.machine_id)
                except Exception as exc:
                    # Only clear `started` when we can confirm the VM is still
                    # Paused; otherwise keep it set so budget accountability
                    # and replaced-ID recovery remain strict.
                    if _confirm_paused(self):
                        self.state["started"] = None
                        self.save()
                        self.unavailable.touch()
                        if self.budget is not None:
                            self._resume_backoff_until = now + 45
                    raise
                self._resume_backoff_until = 0.0
                self.unavailable.unlink(missing_ok=True)
                self.machine_id = resumed.machine_id
                self.state["current"] = self.machine_id
                self.save()
                status = resumed.status
            if status == "Running":
                if busy:
                    if spent < self.limit:
                        if self.budget:
                            # A VM can change IP on resume. The worker pins the SSH
                            # host key by alias across all addresses.
                            running = self.instances.get(self.machine_id)
                            address = IPv4Address(running.public_ip)
                            if not address.is_global or running.status != "Running":
                                raise ValueError("No public render address")
                            config = self.root / "gpu.conf"
                            tmp = self.root / "gpu.tmp"
                            tmp.write_text(f"Host relativ-gpu\n    HostName {address}\n")
                            tmp.replace(config)
                            if self.check_ssh and not _port_open(str(address), 22):
                                self.ready.unlink(missing_ok=True)
                                return
                        self.ready.touch()
                    return
                self.ready.unlink(missing_ok=True)
                if not self.instances.pause(self.machine_id):
                    raise RuntimeError("Pause not confirmed")
                # The SDK acknowledges the request before the VM necessarily
                # finishes pausing. Keep ownership until the provider confirms.
                status = self.instances.get(self.machine_id).status
            if status != "Running":
                self.ready.unlink(missing_ok=True)
            if status == "Paused":
                self._busy_periods = 0
                self.state["spent"] += max(0, now - self.state["started"])
                self.state["started"] = None
                self.save()


def _port_open(host: str, port: int = 22, timeout: float = 2.0) -> bool:
    """Verify TCP reachability so workers do not race sshd right after boot."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _confirm_paused(controller: Controller) -> bool:
    """Return True only when the provider confirms the managed VM stays Paused."""
    try:
        if hasattr(controller.instances, "list") and controller.state.get("name"):
            matches = [
                vm for vm in controller.instances.list()
                if vm.name == controller.state["name"] and vm.template == "vm"
                and vm.gpu_type == "L4" and vm.region == "india-noida-01"
            ]
            if len(matches) == 1:
                if matches[0].machine_id != controller.machine_id:
                    controller.machine_id = matches[0].machine_id
                    controller.state["current"] = controller.machine_id
                return matches[0].status == "Paused"
    except Exception:
        pass
    try:
        check = controller.instances.get(controller.machine_id)
        return check.name == controller.state.get("name") and check.status == "Paused"
    except Exception:
        return False


def main():
    from jarvislabs import Client
    root = Path(os.environ["JL_CONTROL_DIR"])
    with (root / "controller").open("a") as lock, Client() as client:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        budget = LaunchBudget(client.account)
        if os.getenv("JL_CHECK_ONLY") == "1":
            if not budget.check(time.time(), starting=True):
                raise RuntimeError("Launch budget preflight failed")
            print(f"Verified INR grant above {GRANT_FLOOR}, ceiling {CAP_INR}, pilot {PILOT_INR}, max seconds {MAX_SECONDS}")
            return
        controller = Controller(
            root, client.instances, int(os.environ["JL_MACHINE_ID"]),
            MAX_SECONDS, budget=budget, check_ssh=True,
        )
        while True:
            stop_hb = threading.Event()

            def _keep_alive():
                # Keep heartbeat fresh while synchronous SDK resume/pause polls block.
                while not stop_hb.wait(3.0):
                    try:
                        (root / "heartbeat").touch()
                    except OSError:
                        break

            hb_thread = threading.Thread(target=_keep_alive, daemon=True)
            try:
                hb_thread.start()
                controller.tick(time.time())
                (root / "heartbeat").touch()
                stop_hb.set()
                time.sleep(1)
            except Exception as exc:
                stop_hb.set()
                log.error("Compute reconciliation failed: %s: %s", type(exc).__name__, str(exc)[:240])
                time.sleep(10)
            finally:
                stop_hb.set()


if __name__ == "__main__":
    main()
