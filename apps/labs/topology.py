"""Lab topology templates. Memory and CPU come from the resource profile, not the template."""
import re
from dataclasses import dataclass

NAME = re.compile(r"[a-z][a-z0-9-]{0,29}\Z")


@dataclass(frozen=True)
class Machine:
    name: str
    role: str
    extra_disks_gib: tuple[int, ...] = ()
    interfaces: int = 1


@dataclass(frozen=True)
class Template:
    key: str
    letter: str
    title: str
    description: str
    used_for: str
    machines: tuple[Machine, ...]
    enabled: bool = True


TEMPLATES = {t.key: t for t in (
    Template("single", "A", "Single server", "One server with a system disk and one network interface.",
             "Users, permissions, processes, services, scripting, software",
             (Machine("server", "server"),)),
    Template("storage", "B", "Storage server", "One server with two empty virtual disks.",
             "Partitions, LVM, file systems, persistent mounts, swap",
             (Machine("server", "server", (10, 5)),)),
    Template("two-server", "C", "Two servers", "Two servers on one isolated network.",
             "SSH, networking, file transfer, firewall, client and server tasks",
             (Machine("servera", "server"), Machine("serverb", "server")), enabled=False),
    Template("three-server", "D", "Infrastructure, application and client",
             "Three servers on one isolated network.",
             "NFS, autofs, repositories, integrated troubleshooting",
             (Machine("infra", "infrastructure", (10,)), Machine("app", "application"),
              Machine("client", "client")), enabled=False),
)}


def validate_template(template: Template) -> list[str]:
    errors = []
    names = [m.name for m in template.machines]
    if not 1 <= len(names) <= 4:
        errors.append("a lab has one to four machines")
    if len(set(names)) != len(names):
        errors.append("machine names must be unique")
    for machine in template.machines:
        if not NAME.match(machine.name):
            errors.append(f"invalid machine name {machine.name!r}")
        if len(machine.extra_disks_gib) > 4 or any(not 1 <= s <= 20 for s in machine.extra_disks_gib):
            errors.append(f"{machine.name}: at most four extra disks of 1 to 20 GiB")
        if not 1 <= machine.interfaces <= 4:
            errors.append(f"{machine.name}: one to four interfaces")
    return errors
