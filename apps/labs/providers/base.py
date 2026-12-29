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


@dataclass(frozen=True)
class VMSpec:
    ref: VMRef
    image_id: str
    vcpus: int = 2
    memory_mib: int = 2048
    disks: tuple[DiskSpec, ...] = ()
    interfaces: tuple[InterfaceSpec, ...] = (InterfaceSpec("nic0"),)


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


class VirtualizationProvider(ABC):
    name: str
    #: True when no real operating system exists behind the provider.
    is_simulated: bool

    @abstractmethod
    def check_readiness(self) -> Readiness: ...

    @abstractmethod
    def list_base_images(self) -> list[BaseImage]: ...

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

    @abstractmethod
    def resource_usage(self, ref: VMRef) -> ResourceUsage: ...

    @abstractmethod
    def collect_facts(self, ref: VMRef, collectors: list[str]) -> dict:
        """Read system state for grading. Simulated providers must refuse."""
