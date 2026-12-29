# Virtualization, grading and security

## Implemented in Milestone 1B

| Provider | State |
|---|---|
| `LibvirtProvider` + `labd` | Implemented. Lifecycle exercised on real libvirt with software emulation; **awaiting KVM, Fedora, SELinux and RHEL validation** |
| `DevelopmentProvider` | Simulation, labelled as such; refused outside development and test |
| Proxmox | Not started |

**The interface is narrow.** labd accepts one JSON request per connection with a protocol version, a
token and one of a fixed set of verbs with exactly the expected arguments. No verb takes a path, device,
XML or command. There is no network listener. An instance name scopes every object, so two installations
(or the tests) cannot touch each other's labs.

**Permission model.** The web application and worker run as `rhcsa`; they can reach the socket (group
`rhcsa-clients`) and nothing else. labd runs as `rhcsa-labd` in group `libvirt`. Membership of that group
with the system libvirt connection is effectively root on the host: a bug in labd is a host-level bug.
That is why it is small, separate and sandboxed by systemd. Anyone who can read the token and reach the
socket can create and destroy labs, but cannot name host files or other machines.

**Isolation.** Each lab has its own libvirt network with no `<forward>` and no `<ip>`: no route out, and
the host has no address on the bridge, so there is nothing of the host to connect to. There is no DHCP;
addresses are set at first boot (10.66.0.11 upward). Labs are separate layer 2 segments. No host
directory, device or USB passthrough is configured. No lab has internet access, and no option to enable
it exists. Remaining exposure: QEMU or kernel escape (keep the host patched and SELinux enforcing), and
IPv6 link-local on the host bridge (checked by the isolation test).

**Disks.** A base image is copied in at registration, made read-only and checksummed; images with a
backing or data file are refused. Each VM has a qcow2 overlay and new extra disks. No physical disk can
be expressed.

**First boot.** labd writes a NoCloud seed ISO setting the host name, address, `/etc/hosts` and a random
per-lab password (stored hashed in the seed; the application keeps it to show you). The learner reaches
a machine through the browser terminal (below) or `virsh console` on the lab host. The same first boot
installs the small guest agent and, for exercises, prepares the starting state.

**Checkpoints and reset.**

| State | What it is now |
|---|---|
| Clean base | The read-only registered image |
| Initial exercise state | Fresh overlays and empty disks; "Fresh attempt" rebuilds them |
| Learner checkpoint | Copies of **all** of a powered-off VM's disks, restored together |
| Current | The overlays |
| Completed | Not defined until exercises and grading exist |

Multi-disk checkpoints are all-or-nothing per VM: copies are staged, then swapped in. A crash between
swaps could leave a mixture; restore again, or reset. There are no memory snapshots. Labs with several
VMs are checkpointed VM by VM while all are off.

**Terminal (1C).**

| Threat | Control |
|---|---|
| Another site opening a terminal with your cookie | `Origin` must match the host and the host must be allowed; a ticket is also required |
| Stolen or replayed ticket | Random, stored hashed, valid 30 s, single use, bound to the user and the browser session, sent in the first message (never in a URL) |
| Another learner's machine | Ownership checked when the ticket is issued, when it is spent and about every second while connected |
| Access outliving its reason | Closed on sign-out, lab destroy, reset, restore, stop, expiry, machine replacement, account disabled, takeover, and after 4 hours |
| Floods | Six sessions per user, 40 tickets a minute, message size and rate limits, `--ws-max-size` in the service |
| Old output replayed on reconnect | Sequences that would make the terminal reply are removed from the replayed history |
| Hostile guest output | Only rendered by xterm.js; no clipboard add-on, link activation disabled; the page keeps `script-src 'self'` and allows styles by nonce on that page only |
| Recording secrets | Input, output and tickets are never logged or stored; the console backlog is in labd's memory only |
| Host shell | None: bytes go to a guest console or nowhere. The guest agent understands `resize` and `status` only, and its replies are parsed strictly |

Remaining: the console password of each disposable lab is stored so it can be shown to its owner; anyone
with the learner's web session has the learner's terminals; output is in labd's memory until the lab ends.

**Failure and cleanup.** A failed build is destroyed. The worker removes labs that expired, powers off
idle ones (terminal input and activity in the workspace count as use), and destroys tagged objects
that no lab owns. Cleanup acts only on objects carrying this instance's metadata.

# Later design (grading, not built)

Parts below are the Milestone 0 proposal. Where they differ from the section above (utility VM, host
firewall rules, Kickstart golden image), the section above describes what exists.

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
