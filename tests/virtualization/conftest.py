"""Fixtures for tests that create real virtual machines. Opt in with RHCSA_VIRT_TESTS=1.

Destructive only to what labd itself creates, under a test-only instance name, so
existing machines and your own labs are never touched.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

import pytest

from labd.client import call
from labd.config import read_token

INSTANCE = f"virttest-{uuid.uuid4().hex[:8]}"
URI = os.environ.get("RHCSA_VIRT_URI", "qemu:///system")
ROOT = Path(__file__).resolve().parents[2]


def pytest_collection_modifyitems(config, items):
    if os.environ.get("RHCSA_VIRT_TESTS") != "1":
        skip = pytest.mark.skip(reason="real virtualization tests are opt-in: RHCSA_VIRT_TESTS=1")
        for item in items:
            if "virtualization" in item.keywords:
                item.add_marker(skip)


def virsh(*args):
    return subprocess.run(["virsh", "-c", URI, *args], capture_output=True, text=True, check=True).stdout


class Target:
    def __init__(self, socket_path, token_file, state_dir):
        self.socket, self.token_file, self.state_dir, self.instance = socket_path, token_file, state_dir, INSTANCE

    def call(self, verb, **args):
        return call(self.socket, read_token(self.token_file), self.instance, verb, **args)

    def purge(self):
        for lab in self.call("list_labs"):
            self.call("destroy_lab", lab=lab)


@pytest.fixture(scope="session")
def target():
    """The installed labd if RHCSA_LABD_SOCKET is set, otherwise a temporary one (needs root or libvirt)."""
    socket_path = os.environ.get("RHCSA_LABD_SOCKET")
    if socket_path:
        host = Target(socket_path, os.environ.get("RHCSA_LABD_TOKEN_FILE", "/etc/rhcsa/labd.token"),
                      os.environ.get("RHCSA_LABD_STATE_DIR", "/var/lib/rhcsa-labd"))
        yield host
        host.purge()
        return
    image = os.environ.get("RHCSA_VIRT_IMAGE_FILE")
    if not image:
        pytest.fail("Set RHCSA_LABD_SOCKET (installed service) or RHCSA_VIRT_IMAGE_FILE (temporary one)")
    python = os.environ.get("RHCSA_LABD_PYTHON", sys.executable)  # needs python3-libvirt
    work = Path(tempfile.mkdtemp(prefix="rhcsa-virttest-", dir="/var/tmp"))
    work.chmod(0o711)
    (work / "token").write_text(uuid.uuid4().hex + uuid.uuid4().hex)
    emulate = "false" if Path("/dev/kvm").exists() else "true"
    (work / "labd.toml").write_text(
        f'state_dir = "{work}/state"\nsocket_path = "{work}/s"\ntoken_file = "{work}/token"\n'
        f'libvirt_uri = "{URI}"\nallow_emulation = {emulate}\n[limits]\nmin_free_disk_gib = 1\n'
        "reserve_memory_mib = 256\n")
    base = [python, "-m", "labd", "--config", str(work / "labd.toml")]
    manifest = Path(f"{image}.packages")  # written by tools/prepare_image.py
    subprocess.run([*base, "image", "register", image, "--id", "virt-test-image",
                    *(["--packages", str(manifest)] if manifest.exists() else []),
                    "--distro", os.environ.get("RHCSA_VIRT_IMAGE_DISTRO", "almalinux"),
                    "--version", os.environ.get("RHCSA_VIRT_IMAGE_VERSION", "10")],
                   cwd=ROOT, check=True, capture_output=True)
    service = subprocess.Popen([*base, "serve"], cwd=ROOT)
    for _ in range(50):
        if (work / "s").exists():
            break
        time.sleep(0.2)
    host = Target(str(work / "s"), str(work / "token"), str(work / "state"))
    try:
        yield host
        host.purge()
    finally:
        service.terminate()
        service.wait(30)
        shutil.rmtree(work, ignore_errors=True)


@pytest.fixture
def real_provider(settings, target):
    settings.RHCSA_PROVIDER = "libvirt"
    settings.RHCSA_HOSTS = {"local": {"socket": target.socket, "token_file": target.token_file}}
    settings.RHCSA_INSTANCE_ID = target.instance
    settings.RHCSA_BOOT_TIMEOUT_SECONDS = 900
    settings.RHCSA_BOOT_POLL_SECONDS = 3
    yield target
    target.purge()
