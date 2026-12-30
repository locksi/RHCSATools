# Development progress

**Milestone 1D: approved (implemented and tested under software emulation; not validated on a real host).**
**Milestone 1C: approved.**
**Milestone 1B: IMPLEMENTED — AWAITING REAL HOST VALIDATION.**

## Status by area

| Status | Items |
|---|---|
| **Implemented and tested** | Everything from 1A; job queue, lab limits, ownership, topologies A and B; browser terminal (serial and two virtio consoles) with authorization and revocation; permissions and LVM exercises; practice modes, hints, recall checkpoints, attempt history, study time; workspace; grading of guest state with reboot verification, evidence, mistakes and reviews. Guest behaviour on real AlmaLinux 10.3 under emulation, see [testing](testing-report.md) |
| **Implemented, awaiting integration testing** | KVM; Fedora installer, systemd units, SELinux labels; Nginx WebSocket proxying; RHEL 10 images; `tools/virtualization_test.sh`; installation-media Kickstart |
| **Partially implemented** | Today's session (no adaptive plan); storage visualization (conceptual, not live); multi-machine exercises (terminals support several machines; no exercise uses them); installation-media repositories; remote hosts |
| **Planned** | Adaptive planning, live visualizers, timed mock exams, analytics; grading for other categories; topologies C and D |
| **Blocked** | Real-host validation: needs your Fedora machine |

## Milestone 1D (2026-12-29, approved)

See [grading](grading.md). Screenshots are in [screenshots/](screenshots/), prefixed `1d-`; all come from a
real AlmaLinux guest.

### Limitations

- Guest evidence is not tamper-proof: you are root in the machine being examined. No offline inspection.
- Persistence is checked with one reboot. `fstab` options are not judged.
- Two scenarios per level: mastery needs three, so most skills cannot reach Mastered yet.
- No confidence rating and no "20 minutes later" review.
- Exam conditions cover one exercise, not a timed multi-task exam.
- Grading an LVM exercise takes minutes under emulation; on KVM it has not been timed.
- Not validated on KVM, Fedora, host SELinux or RHEL.

## Proposed plan for Milestone 1E (not started)

1. Run the outstanding real-host validation on your Fedora machine and fix what it finds.
2. A third scenario for each permissions and LVM level, so that mastery is reachable.
3. Today's session: offer due reviews and unresolved mistakes first, then the next skill on the path.
4. Confidence rating at submission, feeding the review ladder.

## Milestone 1C (2026-12-29, approved)

Screenshots are in [screenshots/](screenshots/), prefixed `1c-`. Names containing `real-guest` show a real
AlmaLinux VM; `simulated`, `conceptual` and `fake-console` ones do not.

### Limitations

- Consoles are serial lines: no mouse, and the size is set through the guest agent, so it is wrong until
  the agent runs (early boot, emergency mode: use `stty rows R cols C`).
- One viewer per console; a second window takes over.
- The browser keeps Ctrl+W and Ctrl+T except in full screen.
- Diagrams show the exercise's defined starting layout or what you type in, never live guest state.
- The requirement checklist is not saved.
- Only one lab per learner, so an exercise and a free practice lab cannot run together.
- Checkpoint and restore of an exercise lab are on the Practice lab page.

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
8. Grading of both, including the LVM reboot verification.

## Milestone 0 (approved)

Design documents, 62 verified objectives, 97 proposed skills, coverage generator. Approved with the lab
work moved ahead of the learning engine, unlocking at Independent, Django 5.2 LTS, and no Redis or Celery yet.
