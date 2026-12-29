"""The boundary between the application and any virtualization platform.

Learning and grading code depend only on this module. A provider never receives
host paths, device names, XML or shell text from the application.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import StrEnum


class ProviderError(Exception):
    """An infrastructure failure. Never counts as a learner failure."""


class ProviderUnavailable(ProviderError):
    """The platform cannot be used right now."""


class ProviderRejected(ProviderError):
    """The platform refused the request (limits, invalid input). Retrying will not help."""


class CapabilityNotSupported(ProviderError):
    """This provider cannot perform the operation, by design."""


class VMState(StrEnum):
    STOPPED = "stopped"
    RUNNING = "running"
    PAUSED = "paused"
    MISSING = "missing"


@dataclass(frozen=True)
class BaseImage:
    id: str
    label: str
    os_family: str
    os_major: int
    distro: str = ""
    version: str = ""
    compatibility: str = ""  # target, compatible-development, mechanics-only, simulated
    validation: str = ""  # registered, boot-verified, checksum-mismatch
    arch: str = "x86_64"
    size_gib: int = 0
    sha256: str = ""
    registered_at: str = ""
    packages: tuple[str, ...] = ()  # "name version" lines recorded when the image was prepared


@dataclass(frozen=True)
class VMRef:
    """A machine is always addressed through the lab that owns it."""
    lab_id: str
    name: str


@dataclass(frozen=True)
class DiskSpec:
    """A new virtual disk. There is deliberately no way to name a host device."""
    name: str
    size_gib: int


@dataclass(frozen=True)
class InterfaceSpec:
    name: str
    network: str = "lab"
    address: str = ""


@dataclass(frozen=True)
class VMSpec:
    ref: VMRef
    image_id: str
    vcpus: int = 2
    memory_mib: int = 2048
    disks: tuple[DiskSpec, ...] = ()
    interfaces: tuple[InterfaceSpec, ...] = (InterfaceSpec("nic0"),)
    login_password: str = field(default="", repr=False)  # for this disposable machine only
    peers: tuple[str, ...] = ()  # names of all machines in the lab, for /etc/hosts
    setup: dict = field(default_factory=dict)  # declarative exercise starting state, validated by labd


@dataclass(frozen=True)
class HostCapacity:
    cpus: int
    memory_mib: int
    memory_available_mib: int
    storage_total_gib: int
    storage_free_gib: int
    allocated_vms: int
    allocated_vcpus: int
    allocated_memory_mib: int
    allocated_storage_gib: int
    virtualization: str  # kvm, emulated or none


@dataclass(frozen=True)
class VMInfo:
    ref: VMRef
    state: VMState
    vcpus: int = 0
    memory_mib: int = 0
    disks: tuple[DiskSpec, ...] = ()
    interfaces: tuple[InterfaceSpec, ...] = ()
    checkpoints: tuple[str, ...] = ()


@dataclass(frozen=True)
class ConnectionInfo:
    """How a terminal can reach a machine. `token` is opaque and provider-specific."""
    kind: str  # "console" or "shell"
    token: str


@dataclass(frozen=True)
class ResourceUsage:
    vcpus: int
    memory_mib: int
    disk_gib: int


@dataclass(frozen=True)
class ReadinessItem:
    title: str
    status: str  # pass, warn, fail
    detail: str


@dataclass(frozen=True)
class Readiness:
    ready: bool
    summary: str
    items: tuple[ReadinessItem, ...] = field(default=())
    virtualization: str = "none"


class VirtualizationProvider(ABC):
    name: str
    #: True when no real operating system exists behind the provider.
    is_simulated: bool

    @abstractmethod
    def check_readiness(self) -> Readiness: ...

    @abstractmethod
    def list_base_images(self) -> list[BaseImage]: ...

    @abstractmethod
    def host_capacity(self) -> HostCapacity | None:
        """None when there is no real host to measure."""

    @abstractmethod
    def create_network(self, lab_id: str) -> None:
        """Create the lab's isolated network."""

    @abstractmethod
    def destroy_lab(self, lab_id: str) -> None:
        """Remove every machine, disk and network of one lab. Missing is not an error."""

    @abstractmethod
    def list_labs(self) -> list[str]:
        """Lab ids that have anything left on the platform, for orphan cleanup."""

    def boot_ready(self, ref: VMRef) -> bool:
        """Has the operating system reached a login prompt?"""
        return True

    @abstractmethod
    def create_vm(self, spec: VMSpec) -> VMInfo:
        """Create a disposable machine in the stopped state."""

    @abstractmethod
    def start_vm(self, ref: VMRef) -> VMInfo: ...

    @abstractmethod
    def stop_vm(self, ref: VMRef, force: bool = False) -> VMInfo: ...

    @abstractmethod
    def restart_vm(self, ref: VMRef) -> VMInfo: ...

    @abstractmethod
    def pause_vm(self, ref: VMRef) -> VMInfo: ...

    @abstractmethod
    def resume_vm(self, ref: VMRef) -> VMInfo: ...

    @abstractmethod
    def inspect_vm(self, ref: VMRef) -> VMInfo: ...

    @abstractmethod
    def attach_disk(self, ref: VMRef, disk: DiskSpec) -> VMInfo: ...

    @abstractmethod
    def attach_interface(self, ref: VMRef, interface: InterfaceSpec) -> VMInfo: ...

    @abstractmethod
    def create_checkpoint(self, ref: VMRef, name: str) -> VMInfo:
        """Checkpoint a stopped machine."""

    @abstractmethod
    def restore_checkpoint(self, ref: VMRef, name: str) -> VMInfo: ...

    @abstractmethod
    def destroy_vm(self, ref: VMRef) -> None:
        """Remove the machine and its disks. Destroying a missing machine is not an error."""

    @abstractmethod
    def connection_info(self, ref: VMRef) -> list[ConnectionInfo]: ...

    def open_console(self, ref: VMRef, port: str):
        """A connected socket carrying the machine's console bytes."""
        raise CapabilityNotSupported("There is no terminal for this kind of lab")

    def console_resize(self, ref: VMRef, port: str, rows: int, cols: int) -> None:
        raise CapabilityNotSupported("There is no terminal for this kind of lab")

    def setup_status(self, ref: VMRef) -> tuple[str, str]:
        """("ok"|"pending"|"running"|"missing"|"failed", detail)."""
        return "ok", ""

    @abstractmethod
    def resource_usage(self, ref: VMRef) -> ResourceUsage: ...

    @abstractmethod
    def collect_facts(self, ref: VMRef, probe: dict) -> dict:
        """Read system state for grading. Simulated providers must refuse."""

    def boot_state(self, ref: VMRef) -> str:
        """After a reboot: "login", "emergency", "booting" or "off"."""
        return "login"
