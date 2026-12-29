"""First-boot configuration (cloud-init NoCloud seed): host name, accounts and static addresses."""
import json
import shutil
import tempfile
from pathlib import Path

from .guest import cloud_init_files
from .images import run
from .xmlgen import SUBNET, mac_address

USER = "student"


def address(index: int) -> str:
    return f"{SUBNET}.{11 + index}"


def documents(lab: str, vm: str, hostname: str, password_hash: str, interfaces: int, index: int,
              peers: list[str], generation: str, setup: dict | None = None,
              disks: list[str] | None = None) -> dict[str, str]:
    """JSON is valid YAML, which avoids a YAML dependency and any quoting mistakes."""
    hosts = "".join(f"{address(i)} {peer}.lab.example {peer}\n" for i, peer in enumerate(peers))
    user_data = {
        "hostname": hostname,
        "fqdn": f"{hostname}.lab.example",
        "users": [{"name": USER, "groups": ["wheel"], "shell": "/bin/bash", "lock_passwd": False,
                   "passwd": password_hash, "sudo": "ALL=(ALL) ALL"}],
        "chpasswd": {"expire": False, "users": [{"name": "root", "password": password_hash}]},
        "disable_root": False,
        "package_update": False,
        "package_upgrade": False,
        "write_files": [{"path": "/etc/hosts", "append": True, "content": hosts},
                        *cloud_init_files(setup or {}, disks or [])],
        # Run once, then get out of the way of anything the learner changes.
        "runcmd": [["bash", "/usr/local/lib/rhcsa-lab/boot.sh"]],
    }
    ethernets = {}
    for number in range(interfaces):
        entry = {"match": {"macaddress": mac_address(lab, vm, number)}, "dhcp4": False, "dhcp6": False}
        if number == 0:
            entry["addresses"] = [f"{address(index)}/24"]
        ethernets[f"lab{number}"] = entry
    return {
        "user-data": "#cloud-config\n" + json.dumps(user_data, indent=1),
        "meta-data": json.dumps({"instance-id": f"{lab}-{vm}-{generation}", "local-hostname": hostname}),
        "network-config": json.dumps({"version": 2, "ethernets": ethernets}),
    }


def hash_password(password: str) -> str:
    return run(["openssl", "passwd", "-6", "-stdin"], stdin=password + "\n").strip()


def build_iso(target: Path, files: dict[str, str]):
    tool = shutil.which("xorrisofs") or shutil.which("genisoimage")
    if tool is None:
        from .errors import LabdError
        raise LabdError("unavailable", "Install xorriso (or genisoimage)")
    with tempfile.TemporaryDirectory() as directory:
        for filename, content in files.items():
            Path(directory, filename).write_text(content)
        run([tool, "-output", str(target), "-volid", "cidata", "-joliet", "-rock", "-quiet",
             *[str(Path(directory, name)) for name in files]])
    target.chmod(0o600)
