# Virtualization, grading and security (proposed)

Items marked **verify** are untested assumptions to settle in the lab spike.

## Provider interface

`apps/labs/providers/base.py` is the only thing the rest of the application knows about virtualization.

| Provider | State |
|---|---|
| `DevelopmentProvider` | Implemented. Tracks lifecycle only; refuses terminals and grading facts; refused outside development and test |
| `LibvirtProvider` | Interface only. Every operation reports unavailable until labd exists (Milestone 1B) |
| `ProxmoxProvider` | Not started. A future subclass; learning and grading code would not change |

Machines are addressed by lab and name, disks by size only. No call accepts a host path, block device,
XML or shell text, so a lab cannot be pointed at a physical disk.

**Deployments.** Same machine: Django reaches labd on a local Unix socket. Separate KVM host: the same
socket is forwarded over SSH by a restricted key, so labd never listens on the network and Django never
gets a libvirt connection. Several hosts: one socket per host, plus a host record on each lab
(not modelled yet).

## Lab topology

```mermaid
flowchart TB
  subgraph net[Isolated libvirt network per lab, no forwarding]
    S[server: RHEL 10, spare disks, 2 NICs]
    U[utility: RPM repo, Flatpak repo, NFS, DNS, NTP, SSH peer]
  end
```

- Golden images are installed by Kickstart from the RHEL 10 DVD and kept read-only.
- Each attempt uses new QCOW2 overlays plus thin spare disks with fixed serial numbers. Cloud-init or
  first-boot configuration sets per-attempt identity.
- A RHEL 10 guest needs an x86-64-v3 virtual CPU (`host-passthrough`).
- AlmaLinux 10 or Rocky Linux 10 can serve for development. Differences: no `subscription-manager` or
  Red Hat CDN, different repository names, possible package differences. Graders are certified on RHEL.
- "Install from the Red Hat CDN" cannot be done on an isolated network. It gets an opt-in lab profile with
  outbound access, where you type your own subscription credentials into the VM. The app never stores them.

## Lifecycle

| Action | Implementation |
|---|---|
| Start, pause, resume, restart, end | libvirt operations through labd |
| Reset / fresh attempt | Destroy overlays and recreate from golden image, then rerun setup |
| Checkpoint / restore | Offline disk checkpoints first; live memory snapshots later (**verify** with UEFI) |
| Limits | One lab active by default, 2 VMs, memory and disk quotas, idle suspend after 30 minutes |

## Browser terminal

xterm.js connects over an authenticated WebSocket to Django, which relays to labd. Two kinds of tab:

- **Console** (libvirt serial console). Works with no guest network and during boot, needed for boot
  interruption and emergency mode. The golden image puts GRUB and the kernel on the serial port
  (**verify** that the recovery procedure matches what you would do on a graphical console).
- **Shell** (SSH from labd), for normal tabs and resizing.

A graphical console (noVNC) is a later option if serial differs too much from the exam.

## Grading

1. labd collects facts using a fixed, versioned set of read-only commands with machine-readable output
   (`lsblk --json`, `findmnt --json`, `lvs --reportformat json`, `nmcli`, `getent`, `firewall-cmd`, `semanage`).
2. Django evaluates the facts on the host. Outcomes are judged, not command history.
3. For persistent tasks, the host requests a reboot, confirms the boot ID changed, and collects again.
4. Behavioural checks where state is not enough: log in as a user, connect from the utility VM.

**Channel.** Preferred: SSH over virtio-vsock with a grader key, independent of guest networking
(**verify** on RHEL 10). Fallbacks: SSH on the lab network; offline disk inspection with libguestfs when
the guest will not boot. The QEMU guest agent is not preferred, as RHEL restricts command execution
through it (**verify**).

**Trust limit.** You have root in the guest, so anything measured inside it can be faked or broken. That
is acceptable for a personal tool. Guest output is still treated as hostile input: size limits, strict
parsing, never evaluated.

**Outcomes** are `pass`, `fail` or `not_run`:

| Situation | Result |
|---|---|
| Check ran, state wrong | fail |
| Guest booted before your changes and now does not | fail (boot requirement) |
| Setup failed, host error, timeout, labd down, grader exception | not_run; attempt is void |

A submission with any mandatory check `not_run` can never succeed.

## Security model

Assets: the host, your network, your study history, reference solutions.

| Threat | Control |
|---|---|
| Web app compromise reaches the host | Django has no libvirt access; labd offers fixed verbs on a permission-restricted Unix socket |
| labd compromise | libvirt system access is effectively root on the host, so labd is kept small, sandboxed by systemd, with no network listener. Unprivileged `qemu:///session` is evaluated in the spike |
| VM escape | Keep QEMU patched, SELinux sVirt on, no shared folders or device passthrough |
| Guest reaches host or LAN | Isolated network; host firewall drops guest-to-host traffic except required services |
| Unauthenticated terminal access | Login, per-lab ownership check, single-use WebSocket ticket, Origin check |
| Script injection via terminal or facts | Autoescaped templates, strict CSP, terminal data only into xterm.js |
| Answer leakage | Solutions and expected values stay server-side; exam mode enforced by the server, not hidden by CSS |
| Resource exhaustion | Quotas, timeouts, cleanup of orphaned domains and disks |
| Exposure | Bind to localhost by default; TLS through Nginx for LAN use; do not publish to the internet |

Learner shell input is only ever delivered to a guest. No code path passes it to a host shell.
