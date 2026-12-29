# Builds a base image from installation media (RHEL 10 or AlmaLinux 10 DVD ISO).
# See docs/base-images.md. NOT YET RUN: validate on your host and report problems.
# It contains no passwords: the lab service sets per-lab passwords at first boot.
text
lang en_US.UTF-8
keyboard us
timezone UTC --utc
network --bootproto=dhcp --activate
rootpw --lock
selinux --enforcing
firewall --enabled --service=ssh
bootloader --append="console=tty0 console=ttyS0,115200n8"
zerombr
clearpart --all --initlabel --drives=vda
part biosboot --fstype=biosboot --size=1
part /boot --fstype=xfs --size=1024
part / --fstype=xfs --size=1 --grow
services --enabled=sshd,firewalld,NetworkManager,qemu-guest-agent
poweroff

%packages
@^minimal-environment
cloud-init
cloud-utils-growpart
qemu-guest-agent
lvm2
firewalld
autofs
flatpak
%end

%post
# The lab service supplies the datasource; nothing else should be probed.
printf 'datasource_list: [ NoCloud, None ]\n' > /etc/cloud/cloud.cfg.d/90-rhcsa.cfg
dnf clean all
cloud-init clean --logs
truncate -s 0 /etc/machine-id
rm -f /etc/ssh/ssh_host_*
%end
