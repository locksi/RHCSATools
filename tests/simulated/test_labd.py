"""labd through its socket, on a fake hypervisor. Simulated: no virtual machine exists."""
import json
import socket
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from labd import config as labd_config
from labd import xmlgen
from labd.client import call
from labd.errors import LabdError

from .conftest import TOKEN

pytestmark = pytest.mark.simulated
LAB = str(uuid.uuid4())
PASSWORD = "abcdef123456"


def rpc(labd, verb, instance="tests", token=TOKEN, **args):
    return call(labd.config.socket_path, token, instance, verb, **args)


def create(labd, lab=LAB, vm="server", disks=({"name": "disk1", "size_gib": 2},), **changes):
    args = {"lab": lab, "vm": vm, "image": "alma-test", "vcpus": 1, "memory_mib": 1024,
            "disks": list(disks), "interfaces": 1, "password": PASSWORD, **changes}
    return rpc(labd, "create_vm", **args)


def lab_files(labd, lab=LAB):
    return Path(labd.config.state_dir, "labs", lab)


def code_of(call_, *args, **kwargs):
    with pytest.raises(LabdError) as caught:
        call_(*args, **kwargs)
    return caught.value.code


def test_provisioning_builds_overlays_seed_and_isolated_network(labd):
    info = create(labd)
    assert info["state"] == "stopped" and info["address"] == "10.66.0.11"
    names = {p.name for p in lab_files(labd).iterdir()}
    assert {"server-root.qcow2", "server-disk1.qcow2", "server-seed.iso", "lab.json"} <= names
    network = ET.fromstring(labd.host.networks[xmlgen.network_name(LAB)])
    assert network.find("forward") is None and network.find("ip") is None
    domain = ET.fromstring(labd.host.domains[xmlgen.domain_name(LAB, "server")]["xml"])
    interfaces = domain.findall("devices/interface")
    assert [i.get("type") for i in interfaces] == ["network"]
    assert interfaces[0].find("source").get("network") == xmlgen.network_name(LAB)
    assert domain.find("devices/hostdev") is None and domain.find("devices/filesystem") is None
    sources = [d.find("source").get("file") for d in domain.findall("devices/disk")]
    assert all(s.startswith(str(lab_files(labd))) for s in sources)  # never a host device or base image


def test_the_password_is_not_stored_in_clear(labd):
    create(labd)
    assert PASSWORD.encode() not in b"".join(p.read_bytes() for p in lab_files(labd).iterdir())


@pytest.mark.parametrize("changes, code", [
    ({"image": "missing"}, "not_found"), ({"image": "../../etc/passwd"}, "invalid"),
    ({"lab": "../../tmp"}, "invalid"), ({"vm": "a/b"}, "invalid"), ({"memory_mib": 999999}, "limit"),
    ({"vcpus": 64}, "limit"), ({"disks": [{"name": "disk1", "size_gib": 5000}]}, "limit"),
    ({"disks": [{"name": "disk1", "size_gib": 1, "path": "/dev/sda"}]}, "invalid"),
    ({"disks": [{"name": "root", "size_gib": 1}]}, "invalid"), ({"password": "x; rm -rf /"}, "invalid"),
])
def test_bad_requests_create_nothing(labd, changes, code):
    assert code_of(create, labd, **changes) == code
    assert not labd.host.domains and not list(Path(labd.config.state_dir).glob("labs/*/*.qcow2"))


def test_authentication_and_protocol(labd):
    assert code_of(rpc, labd, "capacity", token="wrong" * 10) == "auth"
    assert code_of(rpc, labd, "run_shell", command="id") == "invalid"
    assert code_of(rpc, labd, "list_labs", extra=1) == "invalid"
    with socket.socket(socket.AF_UNIX) as raw:
        raw.connect(labd.config.socket_path)
        raw.sendall(b"not json\n")
        assert json.loads(raw.makefile().readline())["error"]["code"] == "invalid"


def test_peer_user_allowlist(labd):
    labd.server.allowed_uids = {999999}
    assert code_of(rpc, labd, "capacity") == "auth"


def test_another_instance_cannot_see_or_destroy_a_lab(labd):
    create(labd)
    assert code_of(rpc, labd, "start_vm", instance="other", lab=LAB, vm="server") == "not_found"
    rpc(labd, "destroy_lab", instance="other", lab=LAB)
    assert lab_files(labd).exists() and labd.host.domains
    assert rpc(labd, "list_labs", instance="other") == []


@pytest.mark.parametrize("step", ["network", "define"])
def test_partial_provisioning_is_cleaned_up(labd, step):
    labd.host.fail_on = {step}
    assert code_of(create, labd) == "failed"
    assert not labd.host.domains
    assert not list(lab_files(labd).glob("server-*"))


def test_resource_exhaustion(labd):
    labd.config.limits.max_vms = 1
    create(labd)
    assert code_of(create, labd, lab=str(uuid.uuid4())) == "limit"
    labd.config.limits.max_vms = 4
    labd.config.limits.max_storage_gib = 3
    assert code_of(create, labd, lab=str(uuid.uuid4())) == "limit"
    labd.host.available_mib = 512
    assert code_of(rpc, labd, "start_vm", lab=LAB, vm="server") == "limit"


def test_tampered_base_image_is_refused(labd):
    path = labd.service.images.path("alma-test")
    path.chmod(0o644)
    with path.open("ab") as handle:
        handle.write(b"tampered")
    assert code_of(create, labd) == "invalid"
    assert rpc(labd, "list_images")[0]["validation"] == "checksum-mismatch"


def test_registration_checks(labd, qcow2, tmp_path):
    registry = labd.service.images
    with pytest.raises(LabdError, match="SHA-256"):
        registry.register(qcow2, "x", "almalinux", "10", expected_sha256="0" * 64)
    with pytest.raises(LabdError, match="already registered"):
        registry.register(qcow2, "alma-test", "almalinux", "10")
    chained = tmp_path / "chained.qcow2"
    import subprocess
    subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", "-F", "qcow2", "-b", str(qcow2), str(chained)],
                   check=True)
    with pytest.raises(LabdError, match="another file"):
        registry.register(chained, "chained", "almalinux", "10")
    assert registry.register(qcow2, "rhel-10", "rhel", "10.0")["compatibility"] == "target"
    assert registry.get("alma-test")["compatibility"] == "compatible-development"
    assert registry.register(qcow2, "other", "ubuntu", "24.04")["compatibility"] == "mechanics-only"


def test_checkpoint_covers_every_disk(labd):
    create(labd, disks=({"name": "disk1", "size_gib": 1}, {"name": "disk2", "size_gib": 1}))
    files = [lab_files(labd) / f"server-{n}.qcow2" for n in ("root", "disk1", "disk2")]
    originals = [f.read_bytes() for f in files]
    assert rpc(labd, "create_checkpoint", lab=LAB, vm="server", name="a")["checkpoints"] == ["a"]
    for f in files:
        f.write_bytes(b"changed")
    rpc(labd, "restore_checkpoint", lab=LAB, vm="server", name="a")
    assert [f.read_bytes() for f in files] == originals


def test_checkpoint_needs_power_off_and_an_existing_name(labd):
    create(labd)
    assert code_of(rpc, labd, "restore_checkpoint", lab=LAB, vm="server", name="none") == "not_found"
    rpc(labd, "start_vm", lab=LAB, vm="server")
    assert code_of(rpc, labd, "create_checkpoint", lab=LAB, vm="server", name="a") == "conflict"


def test_an_incomplete_checkpoint_is_not_restored(labd):
    create(labd)
    rpc(labd, "create_checkpoint", lab=LAB, vm="server", name="a")
    (lab_files(labd) / "checkpoints" / "a" / "server-disk1.qcow2").unlink()
    before = (lab_files(labd) / "server-root.qcow2").read_bytes()
    assert code_of(rpc, labd, "restore_checkpoint", lab=LAB, vm="server", name="a") == "not_found"
    assert (lab_files(labd) / "server-root.qcow2").read_bytes() == before


def test_orphans_are_listed_and_removed_even_without_a_record(labd):
    create(labd)
    (lab_files(labd) / "lab.json").unlink()
    assert rpc(labd, "list_labs") == [LAB]
    rpc(labd, "destroy_lab", lab=LAB)
    assert not labd.host.domains and not labd.host.networks and not lab_files(labd).exists()


def test_unrelated_host_objects_are_invisible(labd):
    labd.host.domains["production-db"] = {"xml": "<domain><name>production-db</name></domain>",
                                          "state": "running"}
    create(labd)
    rpc(labd, "destroy_lab", lab=LAB)
    assert list(labd.host.domains) == ["production-db"]


def test_records_survive_a_service_restart(labd):
    create(labd)
    labd.stop()
    from labd.service import Service
    labd.service = Service(labd.config, labd.host)
    labd.start()
    assert rpc(labd, "inspect_vm", lab=LAB, vm="server")["state"] == "stopped"


@pytest.mark.parametrize("text", [
    "bogus = 1", "state_dir = 'relative'", "[limits]\nmax_vms = 0", "[limits]\nmax_vm = 2",
    "allow_emulation = 'yes'", "not toml [",
])
def test_invalid_host_configuration_is_rejected(tmp_path, text):
    path = tmp_path / "labd.toml"
    path.write_text(text)
    with pytest.raises(LabdError):
        labd_config.load(path)


def test_the_example_configuration_is_valid():
    assert labd_config.load(Path(__file__).parents[2] / "deploy" / "labd.toml").limits.max_vms > 0
