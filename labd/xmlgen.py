"""libvirt XML, built from validated values only.

The isolation policy lives here: a lab network has no <forward> and no <ip>, so the
host has no address on its bridge and nothing is routed anywhere. A lab machine has
no other kind of interface.
"""
import hashlib
import xml.etree.ElementTree as ET

from .guest import CHANNEL

NS = "urn:rhcsa-lab:1"
ET.register_namespace("rhl", NS)
PREFIX = "rhl-"
SUBNET = "10.66.0"


def domain_name(lab: str, vm: str) -> str:
    return f"{PREFIX}{lab.replace('-', '')}-{vm}"


def network_name(lab: str) -> str:
    return PREFIX + lab.replace("-", "")


def bridge_name(lab: str) -> str:
    return "rhl" + hashlib.sha256(lab.encode()).hexdigest()[:10]  # interface names: 15 characters


def mac_address(lab: str, vm: str, index: int) -> str:
    digest = hashlib.sha256(f"{lab}/{vm}/{index}".encode()).hexdigest()
    return f"52:54:00:{digest[0:2]}:{digest[2:4]}:{digest[4:6]}"


def _sub(parent, tag, text=None, **attributes):
    element = ET.SubElement(parent, tag, {k.rstrip("_"): str(v) for k, v in attributes.items()})
    if text is not None:
        element.text = str(text)
    return element


def _tag(root, instance, lab, vm=""):
    metadata = _sub(root, "metadata")
    ET.SubElement(metadata, f"{{{NS}}}lab", {"instance": instance, "lab": lab, "vm": vm})


def parse_tag(xml: str) -> dict | None:
    """The instance, lab and vm a domain or network belongs to, or None if labd did not make it."""
    element = ET.fromstring(xml).find(f"metadata/{{{NS}}}lab")
    return None if element is None else dict(element.attrib)


def network(instance: str, lab: str) -> str:
    root = ET.Element("network")
    _sub(root, "name", network_name(lab))
    _tag(root, instance, lab)
    _sub(root, "bridge", name=bridge_name(lab), stp="on", delay="0")
    return ET.tostring(root, encoding="unicode")


def _disk(devices, path, target, bus, serial="", cdrom=False):
    disk = _sub(devices, "disk", type="file", device="cdrom" if cdrom else "disk")
    if cdrom:
        _sub(disk, "driver", name="qemu", type="raw")
    else:
        _sub(disk, "driver", name="qemu", type="qcow2", discard="unmap")
    _sub(disk, "source", file=path)
    _sub(disk, "target", dev=target, bus=bus)
    if serial:
        _sub(disk, "serial", serial)
    if cdrom:
        _sub(disk, "readonly")


def disk_target(index: int) -> str:
    return "vd" + "abcdefgh"[index]


def interface(lab: str, vm: str, index: int) -> ET.Element:
    element = ET.Element("interface", {"type": "network"})
    _sub(element, "mac", address=mac_address(lab, vm, index))
    _sub(element, "source", network=network_name(lab))
    _sub(element, "model", type="virtio")
    return element


def extra_disk(path: str, serial: str, index: int) -> str:
    holder = ET.Element("devices")
    _disk(holder, path, disk_target(index), "virtio", serial)
    return ET.tostring(holder[0], encoding="unicode")


def domain(*, instance: str, lab: str, vm: str, kvm: bool, vcpus: int, memory_mib: int,
           disks: list[tuple[str, str]], cdroms: list[str], interfaces: int) -> str:
    """`disks` is [(path, serial)], the system disk first."""
    root = ET.Element("domain", {"type": "kvm" if kvm else "qemu"})
    _sub(root, "name", domain_name(lab, vm))
    _tag(root, instance, lab, vm)
    _sub(root, "memory", memory_mib, unit="MiB")
    _sub(root, "vcpu", vcpus)
    os_element = _sub(root, "os")
    _sub(os_element, "type", "hvm", arch="x86_64", machine="q35")
    _sub(os_element, "boot", dev="hd")
    if cdroms:
        # Tell cloud-init which datasource to use. Without this hint some images look before the
        # seed drive has appeared and switch cloud-init off.
        _sub(os_element, "smbios", mode="sysinfo")
        system = _sub(_sub(root, "sysinfo", type="smbios"), "system")
        _sub(system, "entry", "ds=nocloud", name="serial")
    features = _sub(root, "features")
    _sub(features, "acpi")
    _sub(features, "apic")
    # RHEL 10 needs x86-64-v3: pass the host CPU through, or emulate every feature QEMU has.
    _sub(root, "cpu", mode="host-passthrough" if kvm else "maximum")
    _sub(root, "on_poweroff", "destroy")
    _sub(root, "on_reboot", "restart")
    _sub(root, "on_crash", "restart")
    devices = _sub(root, "devices")
    for index, (path, serial) in enumerate(disks):
        _disk(devices, path, disk_target(index), "virtio", serial)
    if cdroms:
        # virtio-scsi: the one CD-ROM path that every cloud image has a driver for.
        _sub(devices, "controller", type="scsi", model="virtio-scsi")
    for index, path in enumerate(cdroms):
        _disk(devices, path, "sd" + "abcd"[index], "scsi", cdrom=True)
    for index in range(interfaces):
        devices.append(interface(lab, vm, index))
    serial = _sub(devices, "serial", type="pty")
    _sub(serial, "target", port="0")
    console = _sub(devices, "console", type="pty")
    _sub(console, "target", type="serial", port="0")
    # Extra terminals and the resize/status channel are virtio devices, not network connections.
    for port, alias in enumerate(("ua-tab1", "ua-tab2"), start=1):
        extra = _sub(devices, "console", type="pty")
        _sub(extra, "target", type="virtio", port=str(port))
        _sub(extra, "alias", name=alias)
    channel = _sub(devices, "channel", type="unix")
    _sub(channel, "target", type="virtio", name=CHANNEL)
    rng = _sub(devices, "rng", model="virtio")
    _sub(rng, "backend", "/dev/urandom", model="random")
    video = _sub(devices, "video")
    _sub(video, "model", type="none")
    return ET.tostring(root, encoding="unicode")
