# Development progress

**Milestone 1B: IMPLEMENTED — AWAITING REAL HOST VALIDATION.**

## Status by area

| Status | Items |
|---|---|
| **Implemented and tested** | Everything from 1A; job queue and worker; lab limits and resource profiles; ownership; topology templates A and B; labd protocol and lifecycle (fake hypervisor, and real libvirt under emulation with Ubuntu and AlmaLinux 10.3 guests, see [testing](testing-report.md)); non-locking skill map with focus, category, overview and list views |
| **Implemented, awaiting integration testing** | KVM; Fedora installer, systemd units, SELinux labels; RHEL 10 images; adding exercise packages to images; `tools/virtualization_test.sh`; installation-media Kickstart; Nginx |
| **Partially implemented** | Today's session (no adaptive plan); installation-media repositories (registration only, not attached to labs); remote and multiple hosts (configuration only) |
| **Planned** | Browser terminal, exercises, grading, evidence, mastery, reviews, mistakes, visualizers, mock exams, analytics; topologies C and D (schema only) |
| **Blocked** | Real-host validation: needs your Fedora machine |

## Milestone 1B (2026-12-29, awaiting review)

Screenshots are in [screenshots/](screenshots/).

### Limitations

- No browser terminal or grading. A running lab is used with `sudo virsh console` on the lab host.
- Not validated on KVM, Fedora, host SELinux or RHEL.
- The stock AlmaLinux cloud image lacks `lvm2`: add it to the image before storage practice.
- Idle detection sees only application actions, so a lab in console use can be powered off.
- Checkpoints are full copies of a powered-off VM's disks: simple and slow-growing, not live snapshots.
- Images are labelled by what you state at registration.
- The lab password is stored unencrypted in the database, to display it to its owner.

## Outstanding real-host validation

1. `deploy/install-labd.sh` completes on your Fedora release; labd starts under its sandbox.
2. SELinux permits QEMU to open labd's images; no AVC denials.
3. A registered AlmaLinux 10 (with packages added) or RHEL 10 image boots, takes its first-boot settings and reaches a login.
4. `sudo ./tools/virtualization_test.sh` passes with KVM.
5. A lab started from the web page under the systemd worker.

## Plan for Milestone 1C

1. labd verb to relay one lab VM's serial console; SSH over vsock for extra shell tabs (spike on EL10).
2. Django Channels WebSocket: session login, lab ownership, single-use ticket, Origin check, timeouts.
3. xterm.js terminal on the lab page, shown only for real running machines.
4. First two exercises (permissions, then LVM) with setup, task text and a small visual aid; hints.
5. Record study time and terminal activity, which also fixes idle detection.

## Milestone 0 (approved)

Design documents, 62 verified objectives, 97 proposed skills, coverage generator. Approved with the lab
work moved ahead of the learning engine, unlocking at Independent, Django 5.2 LTS, and no Redis or Celery yet.
