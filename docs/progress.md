# Development progress

**Milestone 2: in progress** (see the checkpoint below).
**Milestones 1E, 1D and 1C: approved.** They were tested under software emulation, not on a real host.
**Milestone 1B: IMPLEMENTED — AWAITING REAL HOST VALIDATION.**

## Milestone 2 in progress (working notes, 2027-01-02)

| Area | State |
|---|---|
| 2A audit | Done |
| 2B academy, 2C commands | Implemented; no lessons yet for some later areas |
| 2D, 2E, 2F exercises | Implemented and verified on emulated AlmaLinux guests |
| 2G, 2H, 2I exercises | Implemented; real-guest verification running |
| 2H multi-machine (second host) | Not built: SSH, NFS, autofs, firewall, routing and time skills stay short of mastery |
| Boot console exercises | Not built |
| 2J diagnostic and mock exam | Implemented and unit tested; real-guest run outstanding |
| Visualizers | Storage and permissions only (from 1E); identity, boot, network and SELinux views not built |

Real-guest sweep: `sweep.py FAMILY` per family, recording `tests/fixtures/facts/`.

## Milestone 2 checkpoint

Resume from the first row that is not done. Numbers come from `python manage.py curriculum_audit`.

| Part | State | What exists |
|---|---|---|
| 2A Curriculum audit | Done | Objectives retrieved again on 2027-01-01 and unchanged; 62 objectives mapped to 86 official and 19 supporting skills, plus 6 beyond the exam; environment and verification method for each objective; `curriculum_audit` and the generated [coverage matrix](curriculum-coverage.md) |
| 2B Academy | In progress | Framework complete; 22 lessons in six modules (about 55 planned) |
| 2C Commands | In progress | Library, breakdown, recall drills; 45 commands |
| 2D Essential tools and scripting | In progress | 18 tools and 15 scripting exercises, all verified on an emulated AlmaLinux guest; shell visualizer not yet used in the tools lessons beyond pipes |
| 2E Users, groups and access | In progress | 18 account exercises verified on an emulated AlmaLinux guest, 3 lessons, 8 commands; SSH keys and identity visualizer not done |
| 2F Running systems | In progress | 30 exercises verified on an emulated AlmaLinux guest, 3 lessons; no boot-console exercises (recovery, emergency, manual targets) and no visualizers yet |
| 2G Storage and file systems | Not started | |
| 2H Networking and security | Not started | |
| 2I Packages and automation | Not started | |
| 2J Diagnostic and mock exam | Not started | |

### Decisions made in 2A

- Every skill id from the earlier version is kept, because earned evidence refers to it. A test checks this.
- "Supporting" and "professional" skills are labelled, and professional ones never count as coverage.
- The official page does not state the exam's duration. The default is 150 minutes, marked unconfirmed.
- Registering a system with Red Hat cannot be practised on AlmaLinux without a Red Hat account.

## Status by area

| Status | Items |
|---|---|
| **Implemented and tested** | Everything through 1E, and the parts of Milestone 2 marked done above |
| **Implemented, awaiting integration testing** | KVM; Fedora installer, systemd units, SELinux labels; Nginx WebSocket proxying; RHEL 10 images; `tools/virtualization_test.sh`; `tools/preflight.py` on a Fedora host; installation-media Kickstart |
| **Partially implemented** | Practical coverage of the curriculum; preflight does not test the guest agent or checkpoints without `--integration`; remote hosts |
| **Planned** | The parts of Milestone 2 not started above |
| **Blocked** | Real-host validation: needs your Fedora machine |

## Milestone 1E (2027-01-01, approved)

Screenshots are in [screenshots/](screenshots/), prefixed `1e-`. Names ending `real-guest` show a real
AlmaLinux VM. Names ending `timecontrolled` use simulated dates and replayed guest answers.

### Limitations

- 50 of 62 objectives have no practical exercise, so no readiness estimate is given.
- Mastery, retention and scheduling have been exercised with a controlled clock, not over real weeks.
- Intervals, priorities and time estimates are instructional defaults, not validated.
- The visualizers refresh on request, not continuously. Their access prediction covers mode bits, ACLs and
  directory traversal, not SELinux, read-only mounts or file attributes.
- Recall answers are self-rated. Confidence is optional, so calibration may rest on few answers.
- Rules about how you work (for example "do not reboot before testing fstab") cannot be verified.
- Guest evidence is not tamper-proof. Persistence is checked with one reboot.
- Exam conditions cover one exercise, not a timed multi-task exam.
- Real touch devices, screen readers and browsers other than Chromium are untested.
- Not validated on KVM, Fedora, host SELinux or RHEL.

The proposed next milestone is in the [roadmap](roadmap.md).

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
