#!/usr/bin/env python3
"""Add the packages the exercises need to a copy of an EL10 cloud image.

Boots a throwaway builder VM from an overlay of SOURCE (which is never written),
installs packages with dnf, builds the offline package repositories (guest_content.sh),
removes per-machine identity and writes a flattened OUTPUT image plus OUTPUT.packages
(the installed package manifest).

    python3 tools/prepare_image.py AlmaLinux-10-GenericCloud.qcow2 alma10-rhcsa.qcow2

Needs qemu-img, qemu and xorriso, and network access to the distribution's
repositories from the builder VM (user-mode NAT; nothing on your host is changed).
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PACKAGES = ("lvm2 xfsprogs e2fsprogs dosfstools util-linux shadow-utils coreutils acl sudo vim-enhanced nano less "
            "man-db man-pages info bash-completion parted psmisc procps-ng lsof tar gzip bzip2 xz "
            "policycoreutils-python-utils setools-console setroubleshoot-server selinux-policy-doc audit "
            "firewalld nfs-utils autofs chrony at cronie tuned rsyslog rsync openssh-server openssh-clients httpd "
            "bind-utils dnsmasq traceroute nmap-ncat tcpdump flatpak dnf-plugins-core createrepo_c gnupg2").split()
COMMANDS = ("lvcreate pvcreate vgcreate mkfs.xfs mkfs.ext4 mkfs.vfat lsblk findmnt useradd setfacl sudo vim nano less "
            "man info top stty runuser semanage sesearch sealert ausearch firewall-cmd exportfs automount chronyc at "
            "crontab tuned-adm rsync httpd dig dnsmasq nc flatpak createrepo_c bzip2 lsof").split()
CONTENT = Path(__file__).with_name("guest_content.sh")

SCRIPT = r"""#!/bin/bash
exec > /dev/ttyS0 2>&1
fail() { echo "RHCSA-PREP-FAIL $*"; poweroff; exit 1; }
rpm --import /etc/pki/rpm-gpg/RPM-GPG-KEY-* || true
dnf -y __REPOS__ install __PACKAGES__ || fail "dnf"
for c in __COMMANDS__; do command -v "$c" >/dev/null || fail "missing $c"; done
systemctl enable firewalld || fail "firewalld"
DNF_OPTIONS="__REPOS__" bash /var/log/rhcsa-content.sh || fail "offline content"
rpm -qa --qf 'RHCSA-PKG %{NAME} %{VERSION}-%{RELEASE}\n'
. /etc/os-release
echo "RHCSA-OS $ID $VERSION_ID"
dnf clean all
cloud-init clean --logs
truncate -s 0 /etc/machine-id
rm -f /etc/ssh/ssh_host_* /var/log/rhcsa-prep.sh /var/log/rhcsa-content.sh
sync
echo RHCSA-PREP-OK
poweroff
"""


def run(*command, **kwargs):
    return subprocess.run([str(c) for c in command], check=True, **kwargs)


def seed(directory: Path, repo_base: str) -> Path:
    repos = ""
    if repo_base:
        base = repo_base.rstrip("/")
        repos = ("--disablerepo=* "
                 f"--repofrompath=b,{base}/BaseOS/x86_64/os/ --repofrompath=a,{base}/AppStream/x86_64/os/ "
                 "--enablerepo=b,a")
    script = (SCRIPT.replace("__REPOS__", repos).replace("__PACKAGES__", " ".join(PACKAGES))
              .replace("__COMMANDS__", " ".join(COMMANDS)))
    user_data = {"write_files": [{"path": "/var/log/rhcsa-prep.sh", "permissions": "0700", "content": script},
                                 {"path": "/var/log/rhcsa-content.sh", "permissions": "0700",
                                  "content": CONTENT.read_text()}],
                 "runcmd": [["bash", "/var/log/rhcsa-prep.sh"]]}
    (directory / "user-data").write_text("#cloud-config\n" + json.dumps(user_data))
    (directory / "meta-data").write_text(json.dumps({"instance-id": "rhcsa-prep", "local-hostname": "builder"}))
    iso = directory / "seed.iso"
    tool = shutil.which("xorrisofs") or shutil.which("genisoimage")
    if tool is None:
        sys.exit("Install xorriso")
    run(tool, "-output", iso, "-volid", "cidata", "-joliet", "-rock", "-quiet",
        directory / "user-data", directory / "meta-data")
    return iso


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--repo-base", default="", help="e.g. https://repo.almalinux.org/almalinux/10")
    parser.add_argument("--timeout", type=int, default=3600)
    args = parser.parse_args(argv)
    if args.output.exists():
        sys.exit(f"{args.output} already exists")
    qemu = shutil.which("qemu-kvm") or shutil.which("qemu-system-x86_64") or "/usr/libexec/qemu-kvm"
    kvm = os.access("/dev/kvm", os.R_OK | os.W_OK)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.output.parent) as temporary:
        work = Path(temporary)
        overlay, log = work / "work.qcow2", work / "serial.log"
        run("qemu-img", "create", "-q", "-f", "qcow2", "-b", args.source.resolve(), "-F", "qcow2", overlay)
        iso = seed(work, args.repo_base)
        print(f"Building with {'KVM' if kvm else 'software emulation (slow)'}; this can take a while.", flush=True)
        try:
            run(qemu, "-machine", "q35", "-accel", "kvm" if kvm else "tcg", "-cpu", "host" if kvm else "max",
                "-m", "2048", "-smp", "4", "-display", "none", "-monitor", "none", "-serial", f"file:{log}",
                "-drive", f"file={overlay},if=virtio,format=qcow2",
                "-device", "virtio-scsi-pci", "-drive", f"if=none,id=seed,format=raw,readonly=on,file={iso}",
                "-device", "scsi-cd,drive=seed", "-smbios", "type=1,serial=ds=nocloud",
                "-nic", "user,model=virtio-net-pci", timeout=args.timeout)
        finally:
            text = log.read_text(errors="replace") if log.exists() else ""
            args.output.with_suffix(".log").write_text(text)
        if "RHCSA-PREP-OK" not in text:
            sys.exit(f"Preparation failed; see {args.output.with_suffix('.log')}")
        manifest = sorted(line.split("RHCSA-PKG ", 1)[1].strip() for line in text.splitlines()
                          if "RHCSA-PKG " in line)
        run("qemu-img", "convert", "-c", "-O", "qcow2", overlay, args.output)
    Path(f"{args.output}.packages").write_text("\n".join(manifest) + "\n")
    digest = hashlib.sha256()
    with args.output.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    print(f"Wrote {args.output} ({len(manifest)} packages)\nsha256 {digest.hexdigest()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
