# RHCSA Mastery Lab

A self-hosted application that plans, delivers, grades and schedules RHCSA (EX200) practice.

**Current state: Milestone 0 (design). There is no application yet.** Awaiting review before Milestone 1.

## Understanding of the project

One learner, about 24 hours a week, with real Linux experience. The application decides what to study,
poses problems before explaining, grades the resulting system state on real RHEL virtual machines,
and only calls a skill mastered after independent, varied and delayed success.

The hard parts are not the Django pages. They are:

1. Trustworthy grading of a machine the learner has root on.
2. Enough genuinely different exercises per skill, each proven solvable and gradable.
3. Mastery rules that are strict but do not stall progress.

## Verified facts and proposals

| Verified on 2026-12-29 from the official EX200 page | Not stated on that page (configurable, unverified) |
|---|---|
| Exam is based on RHEL 10 | Duration (search results suggest 2.5 h; some third parties say 3 h) |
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
4. No exam date is set yet.
5. The host is your own equipment, not employer infrastructure used without permission.

## Documents

| Document | Contents |
|---|---|
| [Curriculum coverage matrix](docs/curriculum-coverage.md) | Official objectives, skills, prerequisites |
| [Architecture](docs/architecture.md) | Components, Django apps, stack and versions |
| [Learning design](docs/learning-design.md) | Methodology, algorithms, metrics, recommendations |
| [Database design](docs/database-design.md) | Entity relationships and integrity rules |
| [Virtualization and security](docs/virtualization-security.md) | Lab architecture, grading, isolation |
| [UI wireframes](docs/ui-wireframes.md) | Main screens |
| [Requirements, roadmap, risks](docs/roadmap.md) | Hardware, software, milestones, mitigations |
| [Example learning session](docs/example-session.md) | One skill from first problem to mastery |
| [Progress](docs/progress.md) | Milestone report |
| [Testing report](docs/testing-report.md) | What was actually run |

## Check the curriculum data

```bash
pip install -r requirements-tools.txt
```

```bash
python tools/curriculum.py --check
```

```bash
python -m unittest discover -s tools -v
```
