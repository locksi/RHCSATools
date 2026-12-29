# Base images

A base image is a powered-off, installed system that every lab disk is layered on. It is copied into
labd's state directory, checksummed, made read-only and never written again. **Images and subscription
credentials never go into Git.**

An image needs: qcow2 with no backing file, x86_64, BIOS boot, cloud-init with the NoCloud datasource,
and a serial console login on `ttyS0`. Official RHEL and AlmaLinux cloud images are built this way.

## Option A: a prebuilt cloud image (recommended)

| Distribution | Where | Use |
|---|---|---|
| RHEL 10 | [access.redhat.com](https://access.redhat.com/downloads/content/479/) "KVM Guest Image" (free Developer Subscription) | Exam target |
| AlmaLinux 10 | [almalinux.org/get-almalinux](https://almalinux.org/get-almalinux/) "Cloud / Generic Cloud" | Development until RHEL is available |

AlmaLinux publishes a default x86_64 build (needs x86-64-v3, like RHEL 10) and an `x86_64_v2` build.
Use the default one. Copy the file and its published SHA-256 somewhere readable, then:

```bash
sudo labd-admin image register /var/tmp/AlmaLinux-10-GenericCloud.qcow2 --id alma-10 --distro almalinux --version 10.0 --sha256 PASTE_THE_PUBLISHED_CHECKSUM
```

For RHEL use `--distro rhel --id rhel-10`. Set `--version` to the real minor version. Then delete the copy
in `/var/tmp`.

## Add the packages exercises need: `tools/prepare_image.py`

Lab machines have no network, so everything an exercise uses must already be in the image. The stock
AlmaLinux 10.3 GenericCloud image lacks `lvm2`, `vim`, `nano`, `acl`, `firewalld`, `autofs` and `flatpak`.
The script boots a throwaway builder VM from an overlay of your download (the original is not written),
installs the packages, removes machine identity and writes a new image with a package list:

```bash
python3 tools/prepare_image.py AlmaLinux-10-GenericCloud.qcow2 alma10-rhcsa.qcow2
```

It needs `qemu-img`, QEMU, `xorriso` and, for the builder VM only, internet access. Then register the
result **with its package list**, so the application can refuse an exercise the image cannot run:

```bash
sudo labd-admin image register alma10-rhcsa.qcow2 --id alma-10-rhcsa --distro almalinux --version 10.3 --packages alma10-rhcsa.qcow2.packages
```

Run on 2026-12-29 with AlmaLinux 10.3 (20261207) under software emulation: 521 packages, output
SHA-256 `fe91ffa0…5993b38`. A rebuild installs whatever the repositories hold that day, so yours will
differ. Not run with RHEL: the builder would need a registered system or a local repository
(`--repo-base`).

## Alternative: `virt-customize`

**Not yet run.** Add packages to a copy of the image before registering it ( verify the published checksum first, because
this changes the file, and leave `--sha256` off when registering the result):

```bash
sudo dnf install guestfs-tools
```

```bash
sudo virt-customize -a /var/tmp/AlmaLinux-10-GenericCloud.qcow2 --install lvm2,acl,vim-enhanced,nano,parted,man-pages,firewalld,autofs,flatpak --run-command 'systemctl enable firewalld' --selinux-relabel
```

For RHEL, `virt-customize` also needs a registered system to reach the repositories (see
`--sm-credentials` in its manual); keep credentials out of files and shell history.

## Option B: build from installation media

Not yet run. From the DVD ISO, on the host:

```bash
sudo dnf install virt-install
```

```bash
sudo virt-install --name rhcsa-build --memory 3072 --vcpus 2 --disk path=/var/lib/libvirt/images/rhcsa-base.qcow2,size=10,format=qcow2,bus=virtio --location /var/lib/libvirt/images/rhel-10-dvd.iso --initrd-inject deploy/kickstart/el10-base.ks --extra-args "inst.ks=file:/el10-base.ks console=ttyS0" --osinfo detect=on,require=off --graphics none --noreboot
```

The installer network is only used during the build. When it powers off:

```bash
sudo virsh undefine rhcsa-build
```

```bash
sudo labd-admin image register /var/lib/libvirt/images/rhcsa-base.qcow2 --id rhel-10 --distro rhel --version 10.0
```

## Metadata and checks

`sudo labd-admin image list` shows distribution, version, architecture, format, SHA-256, registration
date, compatibility (`target`, `compatible-development`, `mechanics-only`) and validation
(`registered`, `boot-verified` once a lab from it has reached a login prompt, `checksum-mismatch`).
An installed package list can be attached at registration with `--packages file`; labd does not
extract one itself. `sudo labd-admin image verify ID` recomputes the checksum.

## Installation media as a package repository

`sudo labd-admin media register <dvd.iso> --id ... --distro ... --version ...` records an ISO.
Attaching it to labs from the application is **not implemented yet**; repository exercises need it
(planned with them).
