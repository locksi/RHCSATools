# Requirements, roadmap and risks

## Hardware for the lab host

| | Minimum | Recommended |
|---|---|---|
| CPU | x86-64-v3 with VT-x or AMD-V, 4 cores | 8 threads or more |
| Memory | 16 GB | 32 GB |
| Storage | 100 GB free SSD | 250 GB SSD |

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

Proposed change to your order: a thin end-to-end lab slice (**M1.5**) comes before the learning engine,
because exercises and diagnostics cannot be trusted without real grading, and it carries the most risk.

| Milestone | Delivers | Done when |
|---|---|---|
| 0 Design | These documents, curriculum data | You approve |
| 1 Foundation | Project, auth, profile, curriculum import, graph, dashboard with honest empty states, settings, themes | Tests pass on PostgreSQL; clean install from documented steps |
| **1.5 Lab slice** | Golden image, labd create/reset/destroy, console and shell tabs, one LVM exercise graded with reboot | Reference passes, untouched state fails, on your host |
| 2 Exercise engine | Templates, generator, hints, attempts, feedback, diagnostic, **LVM module complete** | Module certified on real VMs |
| 3 Adaptation | Mastery, scheduler, journal, planner | Algorithm tests with a controlled clock |
| 4 Virtualization, rest | Two-VM topology, utility services, checkpoints, quotas, isolation | Lifecycle and isolation tests |
| 5 Grading, rest | Check library, partial credit, behavioural and offline checks | False-positive and false-negative suites |
| 6 Visuals | Seven visualizers fed from lab facts | Match real state in tests |
| 7 Curriculum | All 62 objectives | Coverage report: each has certified templates in 3 families |
| 8 Mock exams | Blueprints, timing, grading, analysis | End-to-end exam run |
| 9 Hardening | Security review, backup and restore, installer, accessibility | Clean install and restore verified |

Permissions and storage visualizers may move into Milestone 2 with the first modules.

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
