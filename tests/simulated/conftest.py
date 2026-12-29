"""Real labd (socket, protocol, images, disks) on a fake hypervisor."""
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

import pytest

from labd.config import Config, Limits
from labd.server import Server
from labd.service import Service

from .fake_host import FakeHost

TOKEN = "t" * 40
missing = [tool for tool in ("qemu-img", "openssl") if not shutil.which(tool)]
if not (shutil.which("xorrisofs") or shutil.which("genisoimage")):
    missing.append("xorrisofs")


@pytest.fixture
def qcow2(tmp_path):
    if missing:
        pytest.skip(f"needs {', '.join(missing)}")
    path = tmp_path / "source.qcow2"
    subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", str(path), "1G"], check=True)
    return path


class Labd:
    def __init__(self, root: Path, sockets: Path):
        self.host = FakeHost()
        token_file = root / "token"
        token_file.write_text(TOKEN)
        self.config = Config(state_dir=str(root / "state"), socket_path=str(sockets / "s"),
                             token_file=str(token_file), limits=Limits(min_free_disk_gib=0))
        self.service = Service(self.config, self.host)
        self.service.prepare()
        self.server = None

    def start(self):
        self.server = Server(self.service, self.config.socket_path, TOKEN)
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def labd(tmp_path, qcow2):
    with tempfile.TemporaryDirectory() as sockets:  # Unix socket paths are limited to ~100 characters
        instance = Labd(tmp_path, Path(sockets))
        instance.service.images.register(qcow2, "alma-test", "almalinux", "10.0")
        instance.start()
        yield instance
        instance.stop()


@pytest.fixture
def real_lab_settings(settings, labd):
    settings.RHCSA_PROVIDER = "libvirt"
    settings.RHCSA_HOSTS = {"local": {"socket": labd.config.socket_path, "token_file": labd.config.token_file}}
    settings.RHCSA_INSTANCE_ID = "tests"
    return labd
