# Requirements, roadmap and risks

## Hardware for the lab host

Run `python3 tools/host_readiness.py` for a full report (see [deployment](deployment.md)).

| | Minimum | Recommended |
|---|---|---|
| CPU | x86-64-v3 with VT-x or AMD-V, 4 cores | 8 threads or more |
| Memory | 16 GB | 32 GB |
| Storage | 40 GB free SSD | 100 GB or more |

Check yours:

```bash
grep -Ec '(vmx|svm)' /proc/cpuinfo
```

```bash
ld.so --help | grep x86-64-v3
```

The first should be above 0 and the second should say `supported`.

## Software

A supported Fedora release; `qemu-kvm`, `libvirt`, `virt-install`, `libguestfs` tools; Python 3.12+;
PostgreSQL 16+; Nginx; the RHEL 10 DVD ISO.

## The cloud development environment

Checked on 2026-12-29: Ubuntu 24.04, 4 CPUs, 15 GB, Python 3.13, PostgreSQL 16, Redis 7, Node 22.
**No `/dev/kvm`, no virtualization CPU flags, no QEMU or libvirt.** Django work can be built and tested
there. Lab, terminal-to-VM and grader work can only be verified on your host.

## Roadmap

Approved 2026-12-29.

| Milestone | Delivers | Done when | Status |
|---|---|---|---|
| 0 Design | Design documents, curriculum data | Approved | Done |
| 1A Foundation | Django app, curriculum, knowledge map, settings, lab management on a test double, readiness checks | Tests on PostgreSQL, clean install, desktop and mobile review | Done, awaiting your review and Fedora run |
| 1B Virtualization | labd, golden image, `LibvirtProvider`, isolated networks, cleanup | Lifecycle and isolation tests pass on your host | Planned |
| 1C Terminal and first labs | Console and shell tabs; file permissions lab, then LVM lab; hints, attempts, history | Both labs playable on your host | Planned |
| 1D Grading | Fact collectors, requirement checks, partial credit, reboot verification, evidence records | Reference passes, untouched state fails, survives reboot | Planned |
| 2 Exercise engine | Templates, variations, diagnostic, complete LVM module | Templates certified on real VMs | Planned |
| 3 Adaptation | Mastery, spaced repetition, mistake journal, daily planner | Algorithm tests with a controlled clock | Planned |
| 4 Visualizations | Models fed from lab facts | Match real state in tests | Planned |
| 5 Curriculum | All 62 objectives | Each has certified templates in 3 families | Planned |
| 6 Troubleshooting | Fault scenarios, integrated challenges | Certified on real VMs | Planned |
| 7 Mock exams | Timed exams, grading, analysis | End-to-end exam run | Planned |
| 8 Analytics and readiness | Metrics and readiness estimate | Each calculation tested | Planned |
| 9 Hardening | Security review, backup, installer | Restore and clean install verified | Planned |

### February 2027 target

From 29 December 2026 there are about eight weeks. The study itself fits (estimate below), but **the
whole application is unlikely to be finished and validated in that time**, and graded practice does not
exist before 1D. Do not let your preparation wait for it:

1. Start now in a hand-built RHEL 10 or compatible VM, following the learning path order.
2. Treat 1B to 1D as urgent; they give you real graded practice.
3. After 1D, consider pulling a simple mock exam and more task templates ahead of visualizations.

## Study workload estimate

A planning guess for you, to be replaced by diagnostic data: initial learning of 97 skills about 30 to
50 hours, practice to mastery 40 to 60, reviews 15 to 25, mock exams 15 to 20. That is roughly
**100 to 155 hours**, or 5 to 7 weeks at 24 hours a week, assuming the app and labs already work.
Prior experience could lower it.

## Risks

| Risk | Impact | Mitigation |
|---|---|---|
| Content volume: 97 skills, several families each | The largest cost; curriculum may stay incomplete | Composite templates, shared check library, ship by category, coverage report |
| Building competes with studying | Exam readiness slips | Usable slices; study by hand meanwhile |
| Grader false results | Wrong mastery, lost trust | Certification matrix, `not_run` state, supersede rows, a "dispute this result" button |
| No KVM in cloud environment | Lab code untested there | Fake labd for unit tests, clearly labelled; real verification on your host |
| RHEL media or licence | Cannot build golden image | Developer subscription; AlmaLinux for development |
| vsock, serial console or recovery behaviour differs | Rework in grading or boot exercises | Settle all three in M1.5 |
| Flatpak offline repository is awkward to build | SW-03 and SW-04 blocked | Spike early; OCI or ostree repo on the utility VM |
| Reboot grading is slow | Long waits | Grade live first; reboot on final check |
| Exam objectives change | Stale curriculum | Versioned data; re-verify monthly and before booking |
| Mastery thresholds too strict | Stalled progress | Configurable; unlock at Independent; review after 2 weeks of data |
| Scheduler not validated for practical skills | Poor intervals | Log everything; compare against FSRS later |
| Overconfidence from the app's score | Booking too early | Conservative readiness with stated limits |
