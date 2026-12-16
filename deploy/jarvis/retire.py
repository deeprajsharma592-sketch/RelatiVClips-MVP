"""Retire only the explicitly named, disposable launch VM after expiry."""
import os
import json
from pathlib import Path
from time import time

from jarvislabs import Client


def retire(instances, machine_id, expected_name):
    matches = [i for i in instances.list() if i.machine_id == machine_id]
    if not matches:
        return
    vm, = matches
    if (vm.name, vm.template, vm.gpu_type, vm.region) != (
        expected_name, "vm", "L4", "india-noida-01"
    ):
        raise RuntimeError("Refusing to retire a different VM")
    if vm.status == "Running":
        instances.pause(machine_id)
        raise RuntimeError("Waiting for pause before retirement")
    if vm.status != "Paused" or not instances.destroy(machine_id):
        raise RuntimeError("Retry retirement after VM transition")


if __name__ == "__main__":
    if time() < int(os.environ["JL_RETIRE_AT"]):
        raise SystemExit("Retirement date not reached")
    with Client() as client:
        state = json.loads(Path("/control/runtime.json").read_text())
        if state["machine"] != int(os.environ["JL_MACHINE_ID"]) or state["name"] != os.environ["JL_DISPOSABLE_NAME"]:
            raise SystemExit("Pilot identity mismatch")
        retire(client.instances, state.get("current", state["machine"]), state["name"])
