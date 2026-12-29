"""Client for labd, the service that owns libvirt.

The same client serves a local and a remote KVM host: it speaks to a Unix socket,
which for a remote host is forwarded over SSH. This module never imports libvirt.
"""
import time

from labd.client import call, open_console
from labd.config import read_token
from labd.errors import LabdError
from labd.guest import PORTS

from .base import (
    BaseImage,
    ConnectionInfo,
    DiskSpec,
    HostCapacity,
    InterfaceSpec,
    ProviderError,
    ProviderRejected,
    ProviderUnavailable,
    Readiness,
    ReadinessItem,
    ResourceUsage,
    VirtualizationProvider,
    VMInfo,
    VMRef,
    VMSpec,
    VMState,
)

PERMANENT = {"auth", "invalid", "not_found", "conflict", "limit"}
SHUTDOWN_GRACE_SECONDS = 90


class LibvirtProvider(VirtualizationProvider):
    name = "libvirt"
    is_simulated = False

    def __init__(self, socket_path: str, token_file: str = "", instance: str = "default"):
        self.socket_path = socket_path
        self.token_file = token_file
        self.instance = instance

    def _call(self, verb, timeout=None, **args):
        try:
            return call(self.socket_path, read_token(self.token_file), self.instance, verb, timeout, **args)
        except LabdError as exc:
            if exc.code in PERMANENT:
                raise ProviderRejected(exc.message) from None
            if exc.code == "unavailable":
                raise ProviderUnavailable(exc.message) from None
            raise ProviderError(exc.message) from None

    def _vm(self, verb, ref: VMRef, **args) -> VMInfo:
        return self._info(ref, self._call(verb, lab=ref.lab_id, vm=ref.name, **args))

    @staticmethod
    def _info(ref, data):
        return VMInfo(
            ref=ref, state=VMState(data["state"]), vcpus=data.get("vcpus", 0),
            memory_mib=data.get("memory_mib", 0),
            disks=tuple(DiskSpec(**d) for d in data.get("disks", [])),
            interfaces=tuple(InterfaceSpec(f"nic{n}", address=data.get("address", "") if n == 0 else "")
                             for n in range(data.get("interfaces", 0))),
            checkpoints=tuple(data.get("checkpoints", [])))

    def check_readiness(self):
        try:
            report = self._call("readiness", timeout=8)
        except ProviderError as exc:
            return Readiness(False, str(exc))
        items = tuple(ReadinessItem(i["title"], i["status"], i["detail"]) for i in report["items"])
        return Readiness(report["ready"], report["summary"], items, report["virtualization"])

    def host_capacity(self):
        data = self._call("capacity", timeout=8)
        used = data["allocated"]
        return HostCapacity(
            cpus=data["cpus"], memory_mib=data["memory_mib"],
            memory_available_mib=data["memory_available_mib"], storage_total_gib=data["storage_total_gib"],
            storage_free_gib=data["storage_free_gib"], allocated_vms=used["vms"],
            allocated_vcpus=used["vcpus"], allocated_memory_mib=used["memory_mib"],
            allocated_storage_gib=used["storage_gib"], virtualization=data["virtualization"])

    def list_base_images(self):
        return [BaseImage(
            id=r["id"], label=f"{r['distro']} {r['version']}", os_family=r["distro"],
            os_major=int(r["version"].split(".")[0]) if r["version"].split(".")[0].isdigit() else 0,
            distro=r["distro"], version=r["version"], compatibility=r["compatibility"],
            validation=r["validation"], arch=r["arch"], size_gib=r["virtual_size_gib"],
            sha256=r["sha256"], registered_at=r["registered_at"],
            packages=tuple(r.get("packages", ()))) for r in self._call("list_images", timeout=15)]

    def create_network(self, lab_id):
        self._call("create_network", lab=lab_id)

    def destroy_lab(self, lab_id):
        self._call("destroy_lab", lab=lab_id)

    def list_labs(self):
        return self._call("list_labs")

    def create_vm(self, spec: VMSpec):
        return self._vm("create_vm", spec.ref, image=spec.image_id, vcpus=spec.vcpus, memory_mib=spec.memory_mib,
                        disks=[{"name": d.name, "size_gib": d.size_gib} for d in spec.disks],
                        interfaces=len(spec.interfaces), password=spec.login_password,
                        peers=list(spec.peers or (spec.ref.name,)), setup=spec.setup)

    def start_vm(self, ref):
        return self._vm("start_vm", ref)

    def stop_vm(self, ref, force=False):
        """Ask the guest to shut down; cut the power if it does not, or at once when forced."""
        if not force:
            info = self._vm("shutdown_vm", ref)
            deadline = time.monotonic() + SHUTDOWN_GRACE_SECONDS
            while info.state != VMState.STOPPED and time.monotonic() < deadline:
                time.sleep(2)
                info = self.inspect_vm(ref)
            if info.state == VMState.STOPPED:
                return info
        return self._vm("force_off_vm", ref)

    def restart_vm(self, ref):
        return self._vm("restart_vm", ref)

    def pause_vm(self, ref):
        return self._vm("pause_vm", ref)

    def resume_vm(self, ref):
        return self._vm("resume_vm", ref)

    def inspect_vm(self, ref):
        return self._vm("inspect_vm", ref)

    def boot_ready(self, ref):
        return self._call("boot_ready", lab=ref.lab_id, vm=ref.name)

    def attach_disk(self, ref, disk):
        return self._vm("attach_disk", ref, name=disk.name, size_gib=disk.size_gib)

    def attach_interface(self, ref, interface):
        return self._vm("attach_interface", ref)

    def create_checkpoint(self, ref, name):
        return self._vm("create_checkpoint", ref, name=name)

    def restore_checkpoint(self, ref, name):
        return self._vm("restore_checkpoint", ref, name=name)

    def destroy_vm(self, ref):
        self._call("destroy_vm", lab=ref.lab_id, vm=ref.name)

    def connection_info(self, ref) -> list[ConnectionInfo]:
        return [ConnectionInfo("console", port) for port in PORTS]

    def open_console(self, ref, port):
        try:
            return open_console(self.socket_path, read_token(self.token_file), self.instance,
                                lab=ref.lab_id, vm=ref.name, port=port)
        except LabdError as exc:
            raise ProviderRejected(exc.message) from None

    def console_resize(self, ref, port, rows, cols):
        self._call("console_resize", timeout=8, lab=ref.lab_id, vm=ref.name, port=port, rows=rows, cols=cols)

    def setup_status(self, ref):
        result = self._call("setup_status", timeout=12, lab=ref.lab_id, vm=ref.name)
        return result["state"], result["detail"]

    def resource_usage(self, ref):
        info = self.inspect_vm(ref)
        live = info.state in {VMState.RUNNING, VMState.PAUSED}
        return ResourceUsage(vcpus=info.vcpus if live else 0, memory_mib=info.memory_mib if live else 0,
                             disk_gib=sum(d.size_gib for d in info.disks))

    def collect_facts(self, ref, probe):
        return self._call("collect_facts", lab=ref.lab_id, vm=ref.name, probe=probe)

    def boot_state(self, ref):
        return self._call("boot_state", timeout=12, lab=ref.lab_id, vm=ref.name)
