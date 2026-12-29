"""labd configuration (TOML). Unknown keys are errors, so typos never silently relax a limit."""
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path

from .errors import LabdError


@dataclass
class Limits:
    """Hard ceilings, enforced here whatever the web application asks for."""
    max_vms: int = 4
    max_vcpus: int = 8
    max_memory_mib: int = 12288
    max_memory_mib_per_vm: int = 4096
    max_storage_gib: int = 150
    max_disk_gib: int = 20
    max_extra_disks: int = 4
    reserve_memory_mib: int = 1024
    min_free_disk_gib: int = 5


@dataclass
class Config:
    state_dir: str = "/var/lib/rhcsa-labd"
    socket_path: str = "/run/rhcsa-labd/labd.sock"
    socket_group: str = ""
    token_file: str = "/etc/rhcsa/labd.token"
    libvirt_uri: str = "qemu:///system"
    allowed_uids: list = field(default_factory=list)  # empty: rely on socket permissions and token
    allow_emulation: bool = False  # run without KVM (very slow; for testing the service itself)
    limits: Limits = field(default_factory=Limits)


def _build(cls, values):
    unknown = set(values) - {f.name for f in fields(cls)}
    if unknown:
        raise LabdError("invalid", f"Unknown configuration keys: {', '.join(sorted(unknown))}")
    defaults = cls()
    for key, value in values.items():
        expected = type(getattr(defaults, key))
        if expected is not Limits and type(value) is not expected:
            raise LabdError("invalid", f"{key} must be of type {expected.__name__}")
    return cls(**values)


def load(path: str | Path | None) -> Config:
    data = {}
    if path and Path(path).exists():
        try:
            data = tomllib.loads(Path(path).read_text())
        except tomllib.TOMLDecodeError as exc:
            raise LabdError("invalid", f"{path}: {exc}") from None
    if "limits" in data:
        data["limits"] = _build(Limits, data["limits"])
    config = _build(Config, data)
    for key in ("state_dir", "socket_path", "token_file"):
        if not Path(getattr(config, key)).is_absolute():
            raise LabdError("invalid", f"{key} must be an absolute path")
    if any(v <= 0 for k, v in vars(config.limits).items() if k.startswith("max_")):
        raise LabdError("invalid", "Limits must be positive")
    return config


def read_token(path: str) -> str:
    try:
        token = Path(path).read_text().strip()
    except OSError as exc:
        raise LabdError("unavailable", f"Cannot read the labd token file: {exc.strerror}") from None
    if len(token) < 32:
        raise LabdError("invalid", "The labd token is shorter than 32 characters")
    return token
