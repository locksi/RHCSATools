"""Read-only assessment of a machine intended to host the labs.

Standard library only, so it runs on a fresh Fedora host with no virtualenv.
It reads files, looks up programs and runs query-only commands. It changes nothing.
Reports hold no addresses, host names or user names.
"""
import datetime as dt
import grp
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

SCHEMA = 1
DEFAULT_STORAGE = "/var/lib/libvirt/images"
STATUSES = ("pass", "warn", "fail", "skip")
VERDICTS = {"ready": "Ready", "ready_with_warnings": "Ready, with warnings", "not_ready": "Not ready"}

V2_FLAGS = {"cx16", "lahf_lm", "popcnt", "pni", "sse4_1", "sse4_2", "ssse3"}
V3_FLAGS = {"avx", "avx2", "bmi1", "bmi2", "f16c", "fma", "abm", "movbe", "xsave"}
GIB = 1024 ** 3


class Probe:
    """Every way the checks look at the machine. Tests substitute a fake."""

    def read(self, path):
        try:
            return Path(path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None

    def exists(self, path):
        return Path(path).exists()

    def access(self, path):
        return os.access(path, os.R_OK | os.W_OK)

    def listdir(self, path):
        try:
            return sorted(os.listdir(path))
        except OSError:
            return []

    def which(self, program):
        return shutil.which(program)

    def run(self, *command):
        """Return (exit code, output). Only ever called with query commands."""
        try:
            done = subprocess.run(command, capture_output=True, text=True, timeout=15,
                                  env={**os.environ, "LC_ALL": "C"}, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return 127, str(exc)
        return done.returncode, (done.stdout if done.returncode == 0 else done.stderr).strip()

    def free_bytes(self, path):
        current = Path(path)
        while not current.exists() and current != current.parent:
            current = current.parent
        return shutil.disk_usage(current).free

    def arch(self):
        return platform.machine()

    def groups(self):
        names = set()
        for gid in os.getgroups():
            try:
                names.add(grp.getgrgid(gid).gr_name)
            except KeyError:
                pass
        return names

    def is_root(self):
        return os.geteuid() == 0

    def python_version(self):
        return sys.version_info[:3]


def result(check_id, category, title, ok, detail, remedy="", required=True):
    status = "pass" if ok else ("fail" if required else "warn")
    return {"id": check_id, "category": category, "title": title, "status": status,
            "required": required, "detail": detail, "remedy": "" if ok else remedy}


def check_cpu(probe):
    arch = probe.arch()
    yield result("arch", "CPU", "64-bit x86 architecture", arch == "x86_64", arch,
                 "Use an x86_64 machine.")
    cpuinfo = probe.read("/proc/cpuinfo") or ""
    flags = set()
    for line in cpuinfo.splitlines():
        if line.startswith("flags"):
            flags = set(line.partition(":")[2].split())
            break
    missing = sorted((V2_FLAGS | V3_FLAGS) - flags)
    yield result("x86_64_v3", "CPU", "x86-64-v3 instruction set (needed by RHEL 10)", not missing,
                 "All required instructions present" if not missing else "Missing: " + " ".join(missing),
                 "RHEL 10 guests will not boot on this CPU.")
    extension = "Intel VT-x" if "vmx" in flags else "AMD-V" if "svm" in flags else ""
    yield result("virt_ext", "CPU", "Hardware virtualization", bool(extension),
                 extension or "Neither vmx nor svm is visible",
                 "Enable virtualization in firmware settings. Inside a VM, enable nested virtualization.")
    if "hypervisor" in flags:
        yield result("nested", "CPU", "Running on physical hardware", False,
                     "This machine is itself a virtual machine; labs would be nested and slower.",
                     "Prefer a physical host.", required=False)


def check_kvm(probe):
    present = probe.exists("/dev/kvm")
    yield result("kvm_device", "KVM", "/dev/kvm is available", present,
                 "Present" if present else "Not found",
                 "Load the kvm_intel or kvm_amd module and enable virtualization in firmware.")
    if present:
        yield result("kvm_access", "KVM", "Current user can open /dev/kvm", probe.access("/dev/kvm"),
                     "Read and write access" if probe.access("/dev/kvm") else "No access",
                     "Not needed for qemu:///system; needed for unprivileged session labs.",
                     required=False)


def check_memory(probe):
    values = {}
    for line in (probe.read("/proc/meminfo") or "").splitlines():
        key, _, rest = line.partition(":")
        if rest.split():
            values[key] = int(rest.split()[0]) * 1024
    total, available = values.get("MemTotal", 0) / GIB, values.get("MemAvailable", 0) / GIB
    # A nominal 16 GB machine reports a little under 16 GiB.
    if total < 7.5:
        status, note = False, "At least 8 GB is needed for two lab machines."
    elif total < 14.5:
        status, note = None, "16 GB or more is recommended."
    else:
        status, note = True, ""
    item = result("memory_total", "Memory", "Installed memory", status is True,
                  f"{total:.1f} GiB total", note, required=status is False)
    yield item
    yield result("memory_available", "Memory", "Available memory for labs", available >= 6,
                 f"{available:.1f} GiB available now", "Close other workloads before running two VMs.",
                 required=False)


def check_storage(probe, storage_path):
    free = probe.free_bytes(storage_path) / GIB
    detail = f"{free:.0f} GiB free for {storage_path}"
    if free < 40:
        yield result("storage", "Storage", "Free space for images", False, detail,
                     "Free at least 40 GiB; 100 GiB or more is recommended.")
    else:
        yield result("storage", "Storage", "Free space for images", free >= 100, detail,
                     "Usable, but 100 GiB or more is recommended.", required=False)


def check_libvirt(probe):
    virsh = probe.which("virsh")
    yield result("virsh", "libvirt", "libvirt client (virsh)", bool(virsh), virsh or "Not installed",
                 "sudo dnf install libvirt virt-install")
    if not virsh:
        for check_id, title in (("libvirt_connect", "libvirt system connection"),
                                ("libvirt_network", "libvirt virtual networks")):
            yield {"id": check_id, "category": "libvirt", "title": title, "status": "skip",
                   "required": False, "detail": "virsh is not installed", "remedy": ""}
        return
    code, output = probe.run("virsh", "--readonly", "-c", "qemu:///system", "version")
    yield result("libvirt_connect", "libvirt", "libvirt system connection", code == 0,
                 "Connected (read-only)" if code == 0 else output.splitlines()[0][:200] if output else "Failed",
                 "sudo systemctl enable --now virtqemud.socket virtnetworkd.socket virtstoraged.socket")
    if code == 0:
        code, output = probe.run("virsh", "--readonly", "-c", "qemu:///system", "net-list", "--all", "--name")
        names = ", ".join(output.split()) if code == 0 else ""
        yield result("libvirt_network", "libvirt", "libvirt virtual networks", code == 0,
                     f"Defined: {names or 'none (labs create their own isolated networks)'}"
                     if code == 0 else "Could not list networks",
                     "Install and start virtnetworkd.", required=False)


def check_tools(probe):
    qemu = next((p for p in ("/usr/libexec/qemu-kvm",) if probe.exists(p)), None) \
        or probe.which("qemu-system-x86_64")
    yield result("qemu", "QEMU", "QEMU emulator", bool(qemu), qemu or "Not installed",
                 "sudo dnf install qemu-kvm")
    firmware = any(probe.exists(p) for p in (
        "/usr/share/edk2/ovmf/OVMF_CODE.fd", "/usr/share/OVMF/OVMF_CODE.fd",
        "/usr/share/OVMF/OVMF_CODE_4M.fd"))
    yield result("uefi", "QEMU", "UEFI guest firmware", firmware,
                 "Found" if firmware else "Not found", "sudo dnf install edk2-ovmf", required=False)
    for program, required, package in (
            ("qemu-img", True, "qemu-img"), ("xorriso", True, "xorriso"), ("openssl", True, "openssl"),
            ("virt-install", False, "virt-install"), ("ssh", False, "openssh-clients"),
            ("guestfish", False, "guestfs-tools libguestfs"), ("psql", False, "postgresql"),
            ("nginx", False, "nginx"), ("git", False, "git")):
        found = probe.which(program)
        yield result(f"tool_{program}", "Dependencies", program, bool(found), found or "Not installed",
                     f"sudo dnf install {package}", required=required)
    code, _ = probe.run("/usr/bin/python3", "-I", "-c", "import libvirt")
    yield result("python_libvirt", "Dependencies", "libvirt bindings for the system Python", code == 0,
                 "Importable" if code == 0 else "Not installed", "sudo dnf install python3-libvirt")
    version = probe.python_version()
    yield result("python", "Dependencies", "Python 3.12 or newer", version >= (3, 12),
                 ".".join(map(str, version)), "Install a newer Python.")


def check_network(probe):
    names = [n for n in probe.listdir("/sys/class/net") if n != "lo"]
    yield result("interfaces", "Network", "Network interfaces", bool(names),
                 f"{len(names)} besides loopback", "No network interface found.", required=False)
    routes = (probe.read("/proc/net/route") or "").splitlines()[1:]
    default = any(len(r.split()) > 1 and r.split()[1] == "00000000" for r in routes)
    yield result("default_route", "Network", "Default route (for package downloads)", default,
                 "Present" if default else "None", "Needed only to install software.", required=False)
    code, output = probe.run("systemctl", "is-active", "firewalld")
    yield result("firewalld", "Network", "Host firewall (firewalld)", code == 0,
                 "Active" if code == 0 else "Not active",
                 "Enable firewalld so guests can be kept off the host.", required=False)


def check_system(probe):
    release = dict(line.split("=", 1) for line in (probe.read("/etc/os-release") or "").splitlines()
                   if "=" in line)
    name = release.get("PRETTY_NAME", "Unknown").strip('"')
    yield result("os", "System", "Fedora host", release.get("ID", "").strip('"') == "fedora", name,
                 "Fedora is the tested target; other distributions may work.", required=False)
    enforce = (probe.read("/sys/fs/selinux/enforce") or "").strip()
    yield result("selinux", "System", "SELinux enforcing (confines lab VMs)", enforce == "1",
                 {"1": "Enforcing", "0": "Permissive"}.get(enforce, "Not available"),
                 "Keep SELinux enforcing so sVirt can isolate guests.", required=False)


def check_permissions(probe):
    root = probe.is_root()
    yield result("not_root", "Permissions", "Running as a normal user", not root,
                 "root" if root else "Normal user",
                 "The web application must not run as root.", required=False)
    member = "libvirt" in probe.groups()
    yield result("libvirt_group", "Permissions", "Member of the libvirt group", member,
                 "Yes" if member else "No",
                 "Only the lab service account should have this; it is equivalent to root.",
                 required=False)


def verdict_of(results):
    statuses = {r["status"] for r in results}
    if "fail" in statuses:
        return "not_ready"
    return "ready_with_warnings" if "warn" in statuses else "ready"


def run_checks(probe=None, storage_path=DEFAULT_STORAGE, now=None):
    probe = probe or Probe()
    checks = [check_system(probe), check_cpu(probe), check_kvm(probe), check_memory(probe),
              check_storage(probe, storage_path), check_libvirt(probe), check_tools(probe),
              check_network(probe), check_permissions(probe)]
    results = [item for check in checks for item in check]
    stamp = (now or dt.datetime.now(dt.UTC)).replace(microsecond=0).isoformat()
    return {"schema": SCHEMA, "generated_at": stamp, "verdict": verdict_of(results), "results": results}


def parse_report(data):
    """Validate an uploaded report. Unknown keys are dropped and the verdict is recomputed."""
    error = ValueError("That is not a readiness report from tools/host_readiness.py.")
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        raise error
    results = data.get("results")
    if not isinstance(results, list) or not 0 < len(results) <= 200:
        raise error
    clean = []
    for item in results:
        if not isinstance(item, dict) or item.get("status") not in STATUSES:
            raise error
        entry = {}
        for key, limit in (("id", 60), ("category", 40), ("title", 160), ("detail", 400), ("remedy", 400)):
            value = item.get(key, "")
            if not isinstance(value, str):
                raise error
            entry[key] = value[:limit]
        entry["status"], entry["required"] = item["status"], bool(item.get("required"))
        clean.append(entry)
    stamp = data.get("generated_at")
    return {"schema": SCHEMA, "generated_at": stamp[:40] if isinstance(stamp, str) else "",
            "verdict": verdict_of(clean), "results": clean}


def group_results(report):
    groups = {}
    for item in report["results"]:
        groups.setdefault(item["category"], []).append(item)
    return list(groups.items())


def render_text(report):
    marks = {"pass": "PASS", "warn": "WARN", "fail": "FAIL", "skip": "SKIP"}
    lines = [f"RHCSA Mastery Lab host readiness  ({report['generated_at']})"]
    for category, items in group_results(report):
        lines.append(f"\n{category}")
        for item in items:
            lines.append(f"  [{marks[item['status']]}] {item['title']}: {item['detail']}")
            if item["remedy"]:
                lines.append(f"         -> {item['remedy']}")
    counts = {s: sum(r["status"] == s for r in report["results"]) for s in STATUSES}
    lines.append(f"\nResult: {VERDICTS[report['verdict']].upper()}  "
                 f"({counts['pass']} pass, {counts['warn']} warn, {counts['fail']} fail, {counts['skip']} skipped)")
    return "\n".join(lines)
