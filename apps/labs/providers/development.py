"""A test double for building the application without a hypervisor.

It tracks lifecycle state only. There is no operating system, so it offers no
terminal and refuses to produce grading facts.
"""
import json
from dataclasses import asdict
from pathlib import Path

from .base import (
    BaseImage,
    CapabilityNotSupported,
    ConnectionInfo,
    DiskSpec,
    InterfaceSpec,
    ProviderError,
    Readiness,
    ResourceUsage,
    VirtualizationProvider,
    VMInfo,
    VMRef,
    VMSpec,
    VMState,
)

IMAGE = BaseImage(id="simulated-el10", label="Simulated machine (not an operating system)",
                  os_family="none", os_major=10, distro="simulated", compatibility="simulated",
                  validation="registered")
_MEMORY: dict = {}


class DevelopmentProvider(VirtualizationProvider):
    name = "development"
    is_simulated = True

    def __init__(self, state_file: Path | None = None):
        self.state_file = state_file

    def _load(self):
        if self.state_file is None:
            return _MEMORY
        try:
            return json.loads(self.state_file.read_text())
        except (FileNotFoundError, json.JSONDecodeError):
            return {}

    def _save(self, machines):
        if self.state_file is not None:
            self.state_file.parent.mkdir(parents=True, exist_ok=True)
            self.state_file.write_text(json.dumps(machines))

    @staticmethod
    def _key(ref):
        return f"{ref.lab_id}/{ref.name}"

    @staticmethod
    def _info(ref, record):
        return VMInfo(
            ref=ref, state=VMState(record["state"]), vcpus=record["vcpus"],
            memory_mib=record["memory_mib"],
            disks=tuple(DiskSpec(**d) for d in record["disks"]),
            interfaces=tuple(InterfaceSpec(**i) for i in record["interfaces"]),
            checkpoints=tuple(record["checkpoints"]))

    def _require(self, machines, ref):
        try:
            return machines[self._key(ref)]
        except KeyError:
            raise ProviderError(f"No machine {ref.name} in this lab") from None

    def _transition(self, ref, allowed, target):
        machines = self._load()
        record = self._require(machines, ref)
        if VMState(record["state"]) not in allowed:
            raise ProviderError(f"Cannot do that while the machine is {record['state']}")
        record["state"] = target.value
        self._save(machines)
        return self._info(ref, record)

    def check_readiness(self):
        return Readiness(True, "Development provider: lifecycle is simulated. No Linux machines exist.")

    def list_base_images(self):
        return [IMAGE]

    def host_capacity(self):
        return None

    def create_network(self, lab_id):
        pass  # there is nothing to connect

    def destroy_lab(self, lab_id):
        machines = self._load()
        keep = {k: v for k, v in machines.items() if not k.startswith(f"{lab_id}/")}
        if len(keep) != len(machines):
            machines.clear()
            machines.update(keep)
            self._save(machines)

    def list_labs(self):
        return sorted({key.split("/")[0] for key in self._load()})

    def create_vm(self, spec: VMSpec):
        if spec.image_id != IMAGE.id:
            raise ProviderError("Unknown base image")
        machines = self._load()
        if self._key(spec.ref) in machines:
            raise ProviderError("Machine already exists")
        machines[self._key(spec.ref)] = record = {
            "state": VMState.STOPPED.value, "vcpus": spec.vcpus, "memory_mib": spec.memory_mib,
            "disks": [asdict(d) for d in spec.disks],
            "interfaces": [asdict(i) for i in spec.interfaces],
            "checkpoints": {},
        }
        self._save(machines)
        return self._info(spec.ref, record)

    def start_vm(self, ref):
        return self._transition(ref, {VMState.STOPPED}, VMState.RUNNING)

    def stop_vm(self, ref, force=False):
        allowed = {VMState.RUNNING, VMState.PAUSED} if force else {VMState.RUNNING}
        return self._transition(ref, allowed, VMState.STOPPED)

    def restart_vm(self, ref):
        return self._transition(ref, {VMState.RUNNING}, VMState.RUNNING)

    def pause_vm(self, ref):
        return self._transition(ref, {VMState.RUNNING}, VMState.PAUSED)

    def resume_vm(self, ref):
        return self._transition(ref, {VMState.PAUSED}, VMState.RUNNING)

    def inspect_vm(self, ref):
        record = self._load().get(self._key(ref))
        if record is None:
            return VMInfo(ref=ref, state=VMState.MISSING)
        return self._info(ref, record)

    def _append(self, ref, field, item):
        machines = self._load()
        record = self._require(machines, ref)
        if any(existing["name"] == item.name for existing in record[field]):
            raise ProviderError(f"{item.name} is already attached")
        record[field].append(asdict(item))
        self._save(machines)
        return self._info(ref, record)

    def attach_disk(self, ref, disk):
        return self._append(ref, "disks", disk)

    def attach_interface(self, ref, interface):
        return self._append(ref, "interfaces", interface)

    def create_checkpoint(self, ref, name):
        machines = self._load()
        record = self._require(machines, ref)
        if record["state"] != VMState.STOPPED.value:
            raise ProviderError("Stop the machine before creating a checkpoint")
        record["checkpoints"][name] = {"disks": list(record["disks"])}
        self._save(machines)
        return self._info(ref, record)

    def restore_checkpoint(self, ref, name):
        machines = self._load()
        record = self._require(machines, ref)
        if name not in record["checkpoints"]:
            raise ProviderError("No such checkpoint")
        record["disks"] = list(record["checkpoints"][name]["disks"])
        record["state"] = VMState.STOPPED.value
        self._save(machines)
        return self._info(ref, record)

    def destroy_vm(self, ref: VMRef):
        machines = self._load()
        if machines.pop(self._key(ref), None) is not None:
            self._save(machines)

    def connection_info(self, ref) -> list[ConnectionInfo]:
        return []

    def resource_usage(self, ref):
        info = self.inspect_vm(ref)
        live = info.state in {VMState.RUNNING, VMState.PAUSED}
        return ResourceUsage(vcpus=info.vcpus if live else 0, memory_mib=info.memory_mib if live else 0,
                             disk_gib=sum(d.size_gib for d in info.disks))

    def collect_facts(self, ref, collectors):
        raise CapabilityNotSupported("Simulated machines cannot be graded")


