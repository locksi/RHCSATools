# Development progress

**Milestone 1C: implemented and tested under software emulation, awaiting review.**
**Milestone 1B: IMPLEMENTED — AWAITING REAL HOST VALIDATION.**

## Status by area

| Status | Items |
|---|---|
| **Implemented and tested** | Everything from 1A; job queue, lab limits, ownership, topologies A and B; browser terminal (serial and two virtio consoles) with authorization and revocation; permissions and LVM exercises; practice modes, hints, recall checkpoints, attempt history, study time; workspace. Guest behaviour on real AlmaLinux 10.3 under emulation, see [testing](testing-report.md) |
| **Implemented, awaiting integration testing** | KVM; Fedora installer, systemd units, SELinux labels; Nginx WebSocket proxying; RHEL 10 images; `tools/virtualization_test.sh`; installation-media Kickstart |
| **Partially implemented** | Today's session (no adaptive plan); storage visualization (conceptual, not live); multi-machine exercises (terminals support several machines; no exercise uses them); installation-media repositories; remote hosts |
| **Planned** | Grading, evidence, mastery, reviews, mistakes, live visualizers, mock exams, analytics; topologies C and D |
| **Blocked** | Real-host validation: needs your Fedora machine |

## Milestone 1C (2026-12-29, awaiting review)

Screenshots are in [screenshots/](screenshots/), prefixed `1c-`. Names containing `real-guest` show a real
AlmaLinux VM; `simulated`, `conceptual` and `fake-console` ones do not.

### Limitations

- Nothing is graded. Finishing an exercise records "completed without verification".
- Consoles are serial lines: no mouse, and the size is set through the guest agent, so it is wrong until
  the agent runs (early boot, emergency mode: use `stty rows R cols C`).
- One viewer per console; a second window takes over.
- The browser keeps Ctrl+W and Ctrl+T except in full screen.
- Diagrams show the exercise's defined starting layout or what you type in, never live guest state.
- The requirement checklist is not saved.
- Only one lab per learner, so an exercise and a free practice lab cannot run together.
- Checkpoint and restore of an exercise lab are on the Practice lab page.
- Not validated on KVM, Fedora, host SELinux or RHEL.

## Plan for Milestone 1D (not started)

1. labd verb that collects a fixed set of read-only facts from a guest, over a channel the learner's
   console cannot forge easily (spike: offline disk inspection against agent collection).
2. Check definitions per exercise, evaluated in Django; `pass`, `fail`, `not_run`.
3. Reboot verification for anything that must persist.
4. Submit button, per-requirement feedback, "Submitted for grading" and graded states.
5. Evidence rows from graded attempts, honouring the assistance already recorded.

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
6. A terminal through Nginx, and under labd's systemd sandbox.
7. One permissions and one LVM exercise on your own registered image.

## Milestone 0 (approved)

Design documents, 62 verified objectives, 97 proposed skills, coverage generator. Approved with the lab
work moved ahead of the learning engine, unlocking at Independent, Django 5.2 LTS, and no Redis or Celery yet.
