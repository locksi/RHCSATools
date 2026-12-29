#!/usr/bin/env bash
# Install the lab service on a Fedora KVM host. Safe to run again (also used to update).
# Usage, from a checkout:  sudo ./deploy/install-labd.sh
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Run with sudo" >&2; exit 1; }
cd "$(dirname "$0")/.."

dnf install -y qemu-kvm qemu-img libvirt-daemon-kvm libvirt-client python3-libvirt openssl xorriso \
    policycoreutils-python-utils
systemctl enable --now virtqemud.socket virtnetworkd.socket virtstoraged.socket

getent group rhcsa-clients >/dev/null || groupadd --system rhcsa-clients
getent passwd rhcsa-labd >/dev/null || \
    useradd --system --home-dir /var/lib/rhcsa-labd --shell /sbin/nologin rhcsa-labd
usermod -aG libvirt,rhcsa-clients rhcsa-labd
if getent passwd rhcsa >/dev/null; then usermod -aG rhcsa-clients rhcsa; fi

install -d -m 0755 /opt/rhcsa-labd /etc/rhcsa
rm -rf /opt/rhcsa-labd/labd
install -d -m 0755 /opt/rhcsa-labd/labd
install -m 0644 labd/*.py /opt/rhcsa-labd/labd/
[ -e /etc/rhcsa/labd.toml ] || install -m 0644 deploy/labd.toml /etc/rhcsa/labd.toml
if [ ! -e /etc/rhcsa/labd.token ]; then
    (umask 0077; openssl rand -hex 32 > /etc/rhcsa/labd.token)
fi
chgrp rhcsa-clients /etc/rhcsa/labd.token
chmod 0640 /etc/rhcsa/labd.token

install -d -o rhcsa-labd -g rhcsa-labd -m 0711 /var/lib/rhcsa-labd
# SELinux: lab disks must carry the virtual machine image label.
semanage fcontext -a -t virt_image_t '/var/lib/rhcsa-labd(/.*)?' 2>/dev/null || \
    semanage fcontext -m -t virt_image_t '/var/lib/rhcsa-labd(/.*)?'
restorecon -R /var/lib/rhcsa-labd

install -m 0755 deploy/labd-admin /usr/local/sbin/labd-admin
install -m 0644 deploy/rhcsa-labd.service /etc/systemd/system/rhcsa-labd.service
systemctl daemon-reload
systemctl enable rhcsa-labd.service
systemctl restart rhcsa-labd.service
echo
echo "labd installed. Next: register an image, then check the host:"
echo "  sudo labd-admin image register <file.qcow2> --id alma-10 --distro almalinux --version 10.0 --sha256 <sum>"
echo "  sudo labd-admin check"
