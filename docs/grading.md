# Grading and evidence (Milestone 1D)

Grading judges the state of the lab machine. Commands typed, terminal history, ticked boxes and
self-reports are never used.

## Architecture

```text
Submit ─> Django (grading app) ─> lab job "grade" ─> worker
                                                       │  labd verb collect_facts(probe)
                                                       ▼
                        labd validates the probe, attaches the fixed collector script
                                                       │  virtio-serial channel (no network)
                                                       ▼
                        guest agent (root) runs it once; one compressed JSON line comes back
                                                       │
Django: schema check ─> evaluate requirements ─> [reboot ─> collect again] ─> score ─> evidence
```

| Piece | Where |
|---|---|
| Requirement definitions, per scenario | `apps/exercises/checks.py`, `apps/exercises/families/` (server only) |
| Collector (runs in the guest) | `labd/collector.py` |
| Probe validation, payload | `labd/guest.py` |
| Verbs `collect_facts`, `boot_state` | `labd/service.py` |
| Evaluation and scoring | `apps/grading/engine.py`, `schema.py` |
| Submissions, reboot stage, recovery | `apps/grading/services.py` |
| Evidence, mastery, reviews, mistakes | `apps/grading/evidence.py` |

The application sends the guest a **probe**: names of accounts, paths, mount points and the access
questions to ask. Every value is checked against strict patterns. It cannot express a command.
Expected values, weights and solutions stay in Django.

### What is read

`pwd`/`grp` for accounts; `lstat`, `getfacl`, SHA-256 of small files; effective access with
`setpriv … test`; `lsblk`, `pvs`, `vgs`, `lvs` in JSON; `findmnt` (running and `/etc/fstab`); the boot ID.

### Behavioural test

The shared drop box needs files to be created and deleted. The collector copies the directory to a
tmpfs, bind-mounts the copy over the original **in its own private mount namespace**, and tests there.
The real directory is not touched (the real-guest test checks its listing and mode afterwards).
Directories over 200 entries or 4 MiB are not copied; the requirement then reports an error.

### Starting state

After an exercise is prepared and before it is offered, the same facts are collected once and stored
with the lab (`LabEnvironment.baseline`). "Do not recreate the volume or file system" compares
identifiers against it. Without a baseline that rule is **unverifiable**, not passed.

## Methodology

Each requirement ends as **pass**, **fail**, **not run**, **error** or **unverifiable**.

| Property | Meaning |
|---|---|
| Weight | Marks for a pass. Score = passed weight / weight of requirements that got a pass or fail |
| Guard (weight 0) | A restriction an untouched machine already satisfies ("outsiders cannot read"). Earns nothing, but failing it fails the submission |
| Mandatory | Must pass (or be unverifiable) for the submission to pass. All current requirements are mandatory except rules that are only stated |
| Critical | Data destroyed, reserved disk written, file system recreated, groups replaced. The submission is not passed whatever the score |

Partial credit is the score. **Error** never counts for or against: if a mandatory requirement is in
error, a submission is "could not be fully graded", gives no evidence, and can simply be repeated.

Requirements judge results, so alternatives pass: an ACL granting the group search access, `sfdisk`
instead of `parted`, `lvextend` then `resize2fs`, `UUID=` or a device path in `fstab`.
Rules about *how* you worked ("stays mounted while you work") are shown as unverifiable.

Allowances: a logical volume may be one extent over the requested size; a partition within 16 MiB;
a file system counts as filling its volume at 90 % or more.

## Current state and after reboot

| Action | Reboots | Counts as a submission of record |
|---|---|---|
| Check current state | no | No. Failures it shows are remembered as the first result |
| Submit for grading | only when the exercise needs persistence (LVM) | Yes |

The reboot stage, after a warning: collect, power off cleanly, **checkpoint** (name `pregrade`), boot,
watch the serial console for a login prompt or emergency mode, collect again, confirm the boot ID
changed. Nothing in the guest is repaired.

| Seen | Result |
|---|---|
| Correct after the reboot | Persisted |
| Correct before, not after | Temporary configuration (fail) |
| Emergency or maintenance prompt | Boot failed (fail). The console stays open for repair; the checkpoint or a reset are also offered |
| No prompt in time, agent silent, boot ID unchanged, host error | Error. Not counted |

The checkpoint holds the disks as they were before the reboot, so restoring it does not undo a broken
`fstab`. It protects against damage done by the reboot itself.

## Consistency

- Grading is a lab job. One job per lab, so reset, restore, stop and destroy are refused meanwhile;
  one active submission per attempt (database constraint), so duplicates are refused.
- Each submission records lab, machine and **generation** (raised by every reset and restore). A result
  whose generation no longer matches is discarded as superseded.
- Every collection request carries a random id; late answers to earlier requests are ignored.
- Cancel is available while grading.

## Feedback by mode

| Mode | Shows |
|---|---|
| Guided | Status, expected, observed, explanation and area to review; hints remain |
| Independent | Status, expected and observed. Explanations on request, recorded as help |
| Exam conditions | No hints, concept or checking; one submission; full results afterwards |

Explanations describe mechanisms and never contain the solution. Exam mode covers one exercise; timed
multi-task mock exams are Milestone 5.

## Evidence and mastery

One row per attempt and skill keeps the **first** and **final** result, family, scenario, seed,
difficulty, objectives, mode, hint level, assistance, submissions, active time, persistence, verification
method, engine version and date. Submissions themselves are all kept.

| Measure | Rule |
|---|---|
| Practical completion | A passed, final submission |
| Assisted proficiency | Passed with help, or only after feedback |
| Independent proficiency | Passed **first time**, no hint, concept, explanation or guided mode, unseen seed, no solution or guided attempt of that scenario in the last 24 h |
| Delayed retention | An independent pass 7 days or more after the previous pass of that skill |
| Transfer | An independent pass on a scenario never met before, after one on another scenario |
| Mastery | All gates in [learning design §3](learning-design.md) |

"Problem family" in the gates means a **scenario** (for example `add-disk`). Since 1E every covered
skill has at least three ([coverage report](coverage.md)); it is still not reached by repetition.
Reviews at "20 minutes later" are not scheduled.

A failed requirement opens one journal entry per exercise family and concept; repeats update it. Its
states and the review ladder are described in [learning design](learning-design.md). Your own notes are
stored separately from what was observed, and advice is given only as far as the observations support it.

## Engine 1.1 (1E)

- A pass needs every mandatory **and critical** requirement seen to hold. A result with unjudged parts is
  labelled "Not fully verified" or partial, and with nothing judged there is no percentage.
- A mount that worked before the reboot keeps its pass; the persistence failure is recorded separately.
- A failure explained by another one (for example "not persisted" when there is no `fstab` line) costs no
  extra marks and opens no second mistake.
- `fstab` options are judged only where the exercise asks for them.
- Data on its own file system is judged only while that volume is mounted where it belongs. A removed
  volume is a loss; an unmounted one is unverifiable, which also blocks a pass.
- A submission made after an earlier one showed failures is not independent.

## Trust boundaries and limits

```text
[browser] ──HTTPS──> [Django] ──unix socket, token──> [labd] ──virtio channel──> [guest, learner is root]
 untrusted            trusted                          trusted                    UNTRUSTED
```

**Guest evidence is not tamper-proof.** You have root in your own VM and can replace the agent, `python3`,
`lvs`, `getfacl` or `setpriv`, read the collector as it arrives (it names what is looked at, not the
expected values), or print a fake emergency message. This is acceptable for a personal study tool:
you would only mislead yourself. It would not be acceptable for certifying anyone else.

What the host does defend against:

- Guest output is data: size limits (200 kB on the wire, 400 kB unpacked), a time limit, a schema that
  drops anything malformed; never executed, never rendered as markup.
- The application cannot send commands to a guest, and no new way to run anything on the host was added.
- Ordinary guest users cannot open the channel (root only).
- Guest file systems are **never mounted on the host**.

**Offline inspection was considered and not built.** Reading a powered-off disk copy with libguestfs
would resist replaced tools, but not a falsified system state, cannot see mounts or effective access, and
adds a host dependency that parses hostile file systems. It was not prototyped here (libguestfs is not
available in the build container). It remains the candidate cross-check for guests that do not boot.

Other limits:

- Effective access is tested with the account's configured groups, as a new login would have, not with
  the groups of an already-open session.
- Persistence is one reboot. A configuration that works only sometimes can pass.
- SELinux, networking and services are not graded yet; there are no exercises for them.
- `/etc/fstab` is judged by presence and by what mounts after the reboot, not by its options.
- Emergency detection relies on English console messages from RHEL-family systemd.
