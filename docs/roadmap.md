# Requirements, roadmap and risks

## Hardware for the lab host

See [deployment](deployment.md#hardware).

## Software

A supported Fedora release; Python 3.12+; PostgreSQL 16+; Nginx; the packages installed by
`deploy/install-labd.sh`; a RHEL 10 or AlmaLinux 10 base image.

## The cloud development environment

Checked on 2026-12-29: Ubuntu 24.04, 4 CPUs, 15 GB, Python 3.13, PostgreSQL 16, Redis 7, Node 22.
**No `/dev/kvm`.** QEMU and libvirt were installed during 1B, so lab machines run there only under slow
software emulation. KVM, Fedora and SELinux behaviour can only be verified on your host.

## Roadmap

Approved 2026-12-29; sequence revised the same day with the 1B instructions.

| Milestone | Delivers | Status |
|---|---|---|
| 0 Design | Design documents, curriculum data | Done |
| 1A Foundation | Django app, curriculum, knowledge map, settings, readiness checks | Approved |
| 1B Virtualization infrastructure | labd, libvirt provider, jobs, topologies A and B, checkpoints, isolation, Fedora package | Implemented, awaiting real host validation |
| 1C Browser terminal and practical exercises | Console terminals; permissions and LVM exercises; attempts, hints, study time | Approved |
| 1D Automated grading | Fact collection, checks, reboot verification, evidence, mistakes, reviews | Approved |
| 1E Adaptive learning and visualization | 33 scenarios, planner, spaced review, confidence, LVM and permission visualizers, preflight | Awaiting review |
| 2 Core learning and exercise engine | Templates, variations, challenge and diagnostic | Planned |
| 3 Adaptive learning and spaced repetition | Mastery, reviews, mistake journal, planner | Planned |
| 4 Practical exercise library | Templates across categories; topologies C and D | Planned |
| 5 Mock examinations | Timed exams and analysis | Planned |
| 6 Advanced visualizations | Models fed from lab facts | Planned |
| 7 Curriculum and troubleshooting | All 62 objectives, fault scenarios | Planned |
| 8 Analytics and readiness | Metrics and estimate | Planned |
| 9 Production hardening | Security review, backup, installer | Planned |

Essential visual explanations, problem-first tasks and recall practice arrive with the exercises from 1C,
not after them.

### Proposed Milestone 2 (not started)

Coverage of the exam is now the gap: 12 of 62 objectives have a practical exercise.

1. Run `tools/preflight.py --integration` on the Fedora machine and fix what it finds.
2. Exercise families for users and groups, services and boot targets (including root password
   recovery), and SELinux contexts, booleans and ports, each to the 1E standard.
3. Then networking, firewall, scheduling, packages and logs, in that order.
4. A diagnostic that samples every covered skill, and a first timed multi-task mock exam.

### February 2027 target

About eight weeks remain. **The whole application is unlikely to be finished and validated in that
time**, and graded practice does not exist before 1D. Start studying now in a lab (once validated) or a
hand-built VM, following the learning path.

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
| Mastery thresholds too strict | Stalled progress | Configurable; prerequisites only advise; review after 2 weeks of data |
| Scheduler not validated for practical skills | Poor intervals | Log everything; compare against FSRS later |
| Overconfidence from the app's score | Booking too early | Conservative readiness with stated limits |
