"""Acceptance checks for Milestone 1B against real libvirt: web page to running machine.

With /dev/kvm these validate the host. Without it QEMU emulates the CPU: the libvirt,
disk and network behaviour is real, but it is not evidence about KVM.
"""
import hashlib
import json
import subprocess
from pathlib import Path

import pytest
from django.urls import reverse

from apps.labs import services
from apps.labs.models import LabEnvironment
from labd import xmlgen

from .conftest import URI, virsh
from .console import Console

pytestmark = [pytest.mark.django_db, pytest.mark.virtualization]
Status = LabEnvironment.Status


# Minimal cloud images may lack `ping`. Exit 0: a reply came back; 1: none did.
PROBE = ("probe() { python3 -c 'import socket,sys\n"
         "try:\n"
         " s=socket.socket(socket.AF_INET,socket.SOCK_RAW,1); s.settimeout(2)\n"
         " s.sendto(bytes([8,0,247,255,0,0,0,0]),(sys.argv[1],0))\n"
         " while True:\n"
         "  d,a=s.recvfrom(1024)\n"
         "  if d[(d[0]&15)*4]==0 and a[0]==sys.argv[1]: break\n"
         "except OSError: sys.exit(1)' \"$1\"; }")


def step(message):
    print(f"  step: {message}", flush=True)


def names(kind):
    command = ("list", "--all", "--name") if kind == "domain" else ("net-list", "--all", "--name")
    return sorted(n for n in virsh(*command).split() if n)


def fingerprint():
    """Definitions of everything on the host that is not ours, to show it was left alone."""
    found = {}
    for kind, dump in (("domain", "dumpxml"), ("network", "net-dumpxml")):
        for name in names(kind):
            if not name.startswith(xmlgen.PREFIX):
                extra = ["--inactive"]
                key = hashlib.sha256(f"{kind}:{name}".encode()).hexdigest()[:12]  # names stay private
                found[f"{kind}:{key}"] = hashlib.sha256(virsh(dump, name, *extra).encode()).hexdigest()
    return found


def web(client, url_name, *args, **data):
    response = client.post(reverse(url_name, args=args), data, follow=True)
    assert response.status_code == 200
    return response


def act(client, lab, action, expected):
    web(client, "labs:action", lab.id, action)
    lab.refresh_from_db()
    assert lab.status == expected, f"{action}: {lab.status} {lab.last_error}"


def console_for(lab, machine="server"):
    console = Console(URI, xmlgen.domain_name(str(lab.id), machine))
    console.login("root", lab.login_password, timeout=900)
    # The login prompt can appear while first-boot setup is still printing on this console.
    console.run("cloud-init status --wait", timeout=600)
    return console


def lab_for(client, user, template):
    web(client, "labs:create", profile=template, start="1")
    lab = services.current_lab(user)
    assert lab is not None, "no lab was created"
    assert lab.status == Status.RUNNING, f"{lab.status}: {lab.last_error}"
    return lab


def bridge_addresses(lab):
    output = subprocess.run(["ip", "-j", "addr", "show", "dev", xmlgen.bridge_name(str(lab.id))],
                            capture_output=True, text=True, check=True).stdout
    return [a["local"] for entry in json.loads(output) for a in entry.get("addr_info", [])]


def host_addresses():
    output = subprocess.run(["ip", "-4", "-j", "addr"], capture_output=True, text=True, check=True).stdout
    return [a["local"] for e in json.loads(output) for a in e.get("addr_info", []) if not a["local"].startswith("127.")]


def test_storage_lab_lifecycle(client, user, real_provider):
    before = fingerprint()
    client.force_login(user)

    step("1-4: create from the web page, provision, boot")
    lab = lab_for(client, user, "storage")
    domain = xmlgen.domain_name(str(lab.id), "server")
    console = console_for(lab)
    try:
        step("5-6: virtual hardware")
        _, disks = console.run("udevadm settle; lsblk -dnbo SERIAL,SIZE,TYPE | grep disk")
        sizes = {line.split()[0]: int(line.split()[1]) for line in disks.splitlines() if len(line.split()) == 3}
        assert sizes.get("disk1") == 10 * 1024**3 and sizes.get("disk2") == 5 * 1024**3, repr(disks)
        assert console.run("nproc")[1] == str(lab.machines.get().vcpus)
        assert console.run("hostname -s")[1] == "server"
        assert console.run("id student")[0] == 0
        xml = virsh("dumpxml", domain)
        assert xml.count("<interface ") == 1 and "<hostdev" not in xml
    finally:
        console.close()

    step("7: checkpoint with the machine off")
    act(client, lab, "stop", Status.STOPPED)
    act(client, lab, "checkpoint", Status.STOPPED)

    step("8: change the system disk and both data disks")
    act(client, lab, "start", Status.RUNNING)
    console = console_for(lab)
    try:
        assert console.run("echo changed > /root/marker && "
                           "mkfs.ext4 -q -F /dev/disk/by-id/virtio-disk1 && "
                           "mkfs.ext4 -q -F /dev/disk/by-id/virtio-disk2 && sync")[0] == 0
    finally:
        console.close()
    act(client, lab, "stop", Status.STOPPED)

    step("9-10: restore and verify")
    act(client, lab, "restore", Status.STOPPED)
    act(client, lab, "start", Status.RUNNING)
    console = console_for(lab)
    try:
        assert console.run("test -e /root/marker")[0] != 0, "system disk was not restored"
        for disk in ("disk1", "disk2"):
            assert console.run(f"blkid -p /dev/disk/by-id/virtio-{disk}")[0] != 0, f"{disk} was not restored"
        assert console.run("echo again > /root/marker && sync")[0] == 0
    finally:
        console.close()

    step("11: reset to the initial state")
    act(client, lab, "reset", Status.STOPPED)
    act(client, lab, "start", Status.RUNNING)
    console = console_for(lab)
    try:
        assert console.run("test -e /root/marker")[0] != 0, "reset kept old data"
    finally:
        console.close()

    step("12-13: destroy and confirm nothing is left")
    directory = Path(real_provider.state_dir, "labs", str(lab.id))
    act(client, lab, "destroy", Status.DESTROYED)
    assert domain not in names("domain") and xmlgen.network_name(str(lab.id)) not in names("network")
    assert real_provider.call("list_labs") == []
    if directory.parent.exists() and directory.parent.stat().st_mode & 0o4:
        assert not directory.exists()

    step("15: unrelated host objects unchanged")
    assert fingerprint() == before


def test_network_isolation(client, user, other_user, real_provider):
    before = fingerprint()
    client.force_login(user)
    first = lab_for(client, user, "single")
    client.force_login(other_user)
    second = lab_for(client, other_user, "single")

    step("14: no address for the host on lab bridges, nothing routed")
    for lab in (first, second):
        xml = virsh("net-dumpxml", xmlgen.network_name(str(lab.id)))
        assert "<forward" not in xml and "<ip " not in xml
        assert bridge_addresses(lab) == [], "the host is reachable on a lab bridge"

    b = console_for(second)
    a = console_for(first)
    try:
        for console in (a, b):
            assert console.run(PROBE)[0] == 0
        nic = "$(ls /sys/class/net | grep -v lo | head -1)"
        assert b.run(f"ip addr add 10.66.0.99/24 dev {nic}")[0] == 0
        assert b.run("probe 10.66.0.99")[0] == 0, "the reachability probe does not work"
        assert a.run("probe 10.66.0.11")[0] == 0, "the reachability probe does not work"
        step("14: no default route, host and the other lab unreachable")
        assert a.run("ip route show default")[1] == ""
        for address in [*host_addresses(), "192.168.122.1", "1.1.1.1"]:
            assert a.run(f"probe {address}")[0] == 1, f"guest reached {address}"
        a.run(f"ip route add default dev {nic}")  # even a determined learner has nowhere to go
        for address in [*host_addresses(), "10.66.0.99"]:
            assert a.run(f"probe {address}")[0] == 1, f"guest reached {address}"
        assert a.run("ip neigh show 10.66.0.99 | grep -c lladdr")[1] == "0"
    finally:
        a.close()
        b.close()

    real_provider.purge()
    assert fingerprint() == before
