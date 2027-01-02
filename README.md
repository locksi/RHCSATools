# RHCSA Mastery Lab

A self-hosted application that plans, delivers, grades and schedules RHCSA (EX200) practice.

**Current state: Milestone 2 in progress, not complete.** Study lessons in the Academy, practise 241 graded
scenarios across the exam's domains in a browser terminal on a disposable VM, or sit a timed practice exam,
then submit: the resulting system state is graded, with a reboot where the work must
persist, and recorded as evidence, mistakes and reviews. See [grading](docs/grading.md) for what that
evidence can and cannot prove. It has run on real AlmaLinux guests only under software emulation; KVM and
Fedora validation is outstanding. Without a lab host, labs are simulated, labelled so, have no terminal and
are never graded. See [progress](docs/progress.md).

![A graded LVM exercise on a real AlmaLinux guest](docs/screenshots/1d-real-guest-06-lvm-passed.jpg)

## Quick start

See [deployment](docs/deployment.md) for the commands (development and Fedora).

## Understanding of the project

One learner, about 24 hours a week, with real Linux experience. The application decides what to study,
poses problems before explaining, grades the resulting system state on real RHEL virtual machines,
and only calls a skill mastered after independent, varied and delayed success.

The hard parts are not the Django pages. They are:

1. Trustworthy grading of a machine the learner has root on.
2. Enough genuinely different exercises per skill, each proven solvable and gradable.
3. Mastery rules that are strict but do not stall progress.

## Verified facts and proposals

| Verified on 2027-01-01 from the official EX200 page | Not stated on that page (configurable, unverified) |
|---|---|
| Exam is based on RHEL 10 | Duration (150 minutes is assumed, unconfirmed; third parties say 2.5 or 3 h) |
| 62 study points in 10 categories | Pass mark (third parties report 210/300) |
| Hands-on, performance-based | Number of tasks and machines |
| No internet, notes or books | Objective weighting |
| Product documentation is available "for most exams" | |
| Configurations must persist after reboot without intervention | |

Everything else in these documents is a design proposal.

## Assumptions to confirm

1. You have, or can get, an x86-64-v3 machine with hardware virtualization to run Fedora and the labs.
2. You can obtain RHEL 10 installation media (for example through a no-cost Red Hat developer subscription).
3. It is a single-user application, reached from your own network only.
4. The exam target is February 2027, provisional. Set the exact date under Settings.
5. The host is your own equipment, not employer infrastructure used without permission.

## Documents

| Document | Contents |
|---|---|
| [Roadmap, requirements, risks](docs/roadmap.md) | Milestones and status |
| [Architecture](docs/architecture.md) | What is built and what is proposed |
| [Deployment](docs/deployment.md) | Installation |
| [Base images](docs/base-images.md), [compatibility](docs/compatibility.md) | Image preparation; RHEL 10 and AlmaLinux 10 |
| [Troubleshooting](docs/troubleshooting.md) | Lab host faults and cleanup |
| [Grading](docs/grading.md) | Methodology, evidence, trust boundaries |
| [Testing](docs/testing-report.md) | How to test, results, integration package |
| [Progress](docs/progress.md) | Status by area, next milestone, decisions |
| [Inventory](docs/inventory.md) | Exercises, lessons and commands |
| [Curriculum coverage](docs/curriculum-coverage.md) | Official objectives, skills, prerequisites |
| [Exercise coverage and mastery reachability](docs/coverage.md) | Generated report |
| [Learning design](docs/learning-design.md) | Methodology, algorithms, metrics |
| [Database design](docs/database-design.md) | Entities |
| [Virtualization and security](docs/virtualization-security.md) | Providers, labs, grading, isolation |
| [UI wireframes](docs/ui-wireframes.md), [example session](docs/example-session.md) | Milestone 0 design |

## Repository layout

`apps/` Django apps · `labd/` lab service · `config/` settings per environment · `templates/`, `static/` interface ·
`curriculum/` versioned data · `tools/` readiness, curriculum and integration scripts · `deploy/`
systemd and Nginx · `tests/` unit, integration and browser tests
