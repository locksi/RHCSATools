# Architecture

## Added in Milestone 2

- `apps/academy`: lessons and the command reference from `academy/*.yaml`. Reading and drills create no evidence.
- `apps/exercises/families`: twelve families. A family describes setup and checks as data; labd validates the
  setup (`labd/guest.py`) and the guest collector answers a fixed set of read-only queries (`labd/collector.py`).
- `apps/exercises/exam.py`, `exams.py`, `study_plan.py`: a practice exam is a composite exercise built from a
  seed and graded by the ordinary pipeline. The deadline is held by the server; the lab worker submits expired
  exams; middleware closes lessons, notes and the journal while one runs.
- `apps/exercises/overview.py`: tables of observed accounts, services, network, SELinux and package state.

## Added in Milestone 1E: adaptive learning and visualizers

- **Planner, analytics, coverage and recall are computed on request** from evidence, reviews, mistakes and
  the exercise definitions (`apps/analytics/planner.py`, `insights.py`, `apps/exercises/coverage.py`).
  No plan is stored, so there is nothing to go stale or to catch up.
- **Observing a machine is a lab job** (`observe`), so it cannot overlap grading, reset or restore. It
  reuses `collect_facts` without the behaviour tests, at most every 5 s, and keeps 6 rows per attempt
  (`grading.Observation`). The lab's generation number marks rows stale after a reset or restore.
- **Drawings are server-rendered SVG and tables** (`apps/grading/visual.py`, `apps/exercises/dac.py`):
  no chart or graph library was added, the content security policy is unchanged, and the logic is tested
  in Python. What-if questions are GET requests evaluated on the server; nothing is sent to the guest.
- The collector now also reports the mount table, `/etc/fstab`, swap areas and parent directories. labd
  must be reinstalled on upgrade.
- Migrations: `accounts 0002`, `exercises 0003` and `0004`, `grading 0002` and `0003`.

## Added in Milestone 1D: grading

A new `grading` app turns guest facts into results and results into evidence; [grading](grading.md) has
the design. Decisions:

- **Guest agent over the existing virtio channel**, not SSH over vsock as proposed in Milestone 0: it needs
  no guest network, no key and no `vhost_vsock`, and it was already there.
- **The collector travels with each request** instead of being baked into images, so updating the
  application updates it, and images need nothing new.
- **Requirements live beside their exercise generator**, so parameters are written once.
- **Grading is a lab job** (`jobs.register`), which gives exclusion against reset and restore, progress,
  cancel and timeouts without new machinery.
- **labd gained two verbs**, `collect_facts` (validated probe in, untrusted JSON out) and `boot_state`
  (reads the serial console). Upgrade labd together with the application.

## Added in Milestone 1C: terminal and exercises

```mermaid
flowchart LR
  X[Browser: xterm.js] -->|HTTPS: ticket| D[Django views]
  X <-->|WSS /ws/terminal/| W[ASGI terminal app]
  D --> P[(PostgreSQL)]
  W -->|authorize, recheck every second| P
  W <-->|Unix socket: console verb, then raw bytes| L[labd console hub]
  L <-->|virDomainOpenConsole| G[guest: ttyS0, hvc0, hvc1]
  L -->|virtio-serial channel: size, setup status| A[guest agent]
```

- **Terminals are consoles, not network logins.** The serial console (`ttyS0`) plus two virtio consoles
  (`hvc0`, `hvc1`) work with no guest network, through boot, emergency mode and reboots. SSH over vsock
  was considered for extra tabs: it needs `/dev/vhost-vsock` (absent in the build environment) and a
  running guest network stack, so consoles were chosen. There is no SSH from the host into guests.
- **labd** keeps one stream per console with the last 64 KiB of output, so a refresh or reconnect shows the
  screen again. One client is attached at a time; a newer one takes over.
- **WebSockets** are a plain ASGI application beside Django. Django Channels was not needed: there is no
  fan-out, only one browser to one console.
- **Exercises** (`apps/exercises`) are Python generators: family, level, scenario and seed give the same
  problem every time. The starting state is a declarative description (accounts, files, volumes) that labd
  validates and renders into the guest's first-boot script; the application never sends commands.
  Reference solutions stay on the server, for tests now and grading later.
- **Attempts** keep their own record, independent of the lab, so reset and destroy lose no history.
- **Study time** is reported by the browser only for activity in a visible tab, and credited at most once
  per moment however many tabs report.

## Built in Milestone 1B

```mermaid
flowchart TB
  B[Browser: htmx, vanilla JS, Cytoscape] --> N[Nginx, TLS] --> U[Uvicorn: Django 5.2]
  U -->|queue a LabJob, return at once| P[(PostgreSQL)]
  W[lab_worker process] -->|claim, heartbeat, retry, sweep| P
  W --> I{VirtualizationProvider}
  U -->|read-only status calls| I
  I --> D[DevelopmentProvider: simulated, dev and test only]
  I --> C[LibvirtProvider]
  C -->|JSON over Unix socket: token, fixed verbs| L[labd, own user, no web code]
  L --> V[libvirt / QEMU / KVM]
  V --> M[lab VMs on a per-lab network with no forwarding and no host address]
  L --> F[(read-only base images, per-lab overlays, checkpoints, seed ISOs)]
```

| Part | Responsibility | Privilege |
|---|---|---|
| Django web | Ownership, limits, queueing, display | No libvirt access, no root |
| `manage.py lab_worker` | Runs jobs outside requests; boot waiting; expiry, idle and orphan sweeps | Same as web |
| `labd/` | The only code that talks to libvirt. Standard library plus `python3-libvirt` | `libvirt` group (root-equivalent) |

Jobs are rows in the database (no Redis or Celery). States: queued, running, completed, failed, timed out,
cancelled. A partial unique constraint allows one active job per lab, so double clicks and refreshes do
not create duplicates. A worker that dies leaves a stale heartbeat; another worker requeues or fails the
job and removes half-built machines.

A separate KVM host, several hosts and Proxmox are provided for, not built: hosts are named entries in
`RHCSA_HOSTS`, each lab records its host, and the application depends only on
`apps/labs/providers/base.py`. A remote host would be reached by forwarding labd's socket over SSH; this
has not been tested.

## Built in Milestone 1A

```mermaid
flowchart LR
  B[Browser: htmx, vanilla JS, Cytoscape] --> N[Nginx, TLS]
  N --> U[Uvicorn: Django 5.2]
  U --> P[(PostgreSQL, SQLite in development)]
  U --> S[labs.services]
  S --> I{VirtualizationProvider}
  I --> D[DevelopmentProvider: simulated]
  I -.-> L[LibvirtProvider: awaits labd]
  H[tools/host_readiness.py] -. JSON report .-> U
```

Apps built: `core`, `accounts`, `curriculum`, `labs`, `analytics`. The others arrive with their features.
Changes from the Milestone 0 proposal:

| Proposed | Built | Why |
|---|---|---|
| Tailwind standalone CLI | Hand-written CSS with design tokens | No build step, small, meets the "equivalent approach" option |
| Alpine.js | Small plain scripts | Keeps a strict Content-Security-Policy (no `unsafe-eval`) |
| Python 3.12 or 3.13 | Tested on 3.13 only | 3.12 is untested |

All front-end assets are served locally ([list](../static/vendor/THIRD_PARTY.md)).

# Original proposal (Milestone 0)

## Components

```mermaid
flowchart LR
  B[Browser: HTMX, Alpine, xterm.js] -->|HTTPS and WSS| N[Nginx]
  N --> D[Django ASGI monolith]
  D --> P[(PostgreSQL)]
  D -->|Unix socket, fixed verbs| L[labd: lab manager]
  L --> V[libvirt / QEMU / KVM]
  V --> S[server VM]
  V --> U[utility VM]
  L -->|fact collection| S
```

- **Django monolith.** All learning logic. It has no libvirt access and runs no learner input.
- **labd.** A small separate service, the only process allowed to talk to libvirt. It accepts
  typed requests (create, start, suspend, reset, checkpoint, restore, destroy, open terminal, collect facts).
  It accepts no XML, file paths or shell text from Django.
- **Grading.** labd collects raw facts from guests; Django evaluates them against the versioned
  grading definition. Expected answers never enter the guest.

## Django apps

| App | Owns |
|---|---|
| `accounts` | Authentication, learner profile, availability, preferences, qualifications |
| `curriculum` | Versioned objectives, skills, prerequisite graph, lessons, references |
| `exercises` | Templates, parameter generation, instances, hints |
| `learning` | Sessions, attempts, submissions, evidence |
| `grading` | Check definitions, evaluation, results |
| `mastery` | Policies, skill states |
| `reviews` | Scheduler and review history |
| `mistakes` | Mistake journal and recurrence |
| `planner` | Daily plan, recommendations, diagnostic selection |
| `labs` | Lab records, labd client, terminal consumers |
| `exams` | Mock exam blueprints and attempts |
| `analytics` | Metric calculations and dashboard |

Changes from the suggested list: `diagnostics` and `scheduling` merge into `planner` (both choose the next
activity), `terminals` into `labs`, `dashboard` into `analytics`. Visualizations are front-end components
fed by `labs` facts, not a Django app.

Each app keeps business rules in plain `services.py` functions that take data and a clock and return
results, so the algorithms can be tested without HTTP or a VM.

## Stack

Latest releases seen on PyPI and npm on 2026-12-29:

| Component | Choice | Reason |
|---|---|---|
| Python | 3.12 or 3.13 | Supported by the whole set |
| Django | **5.2 LTS**, not 6.1.4 | Longer support; plan a move to the next LTS (6.2, expected 2027) |
| Channels | 4.3.x | Terminal WebSockets |
| ASGI server | Uvicorn 0.58 | Behind Nginx, under systemd |
| PostgreSQL | 16 or newer | SQLite only for early development; run tests on PostgreSQL from Milestone 1 |
| DRF | Not initially | Server-rendered HTMX needs no public API |
| Redis and Celery | **Deferred** | One user. labd tracks its own long jobs; systemd timers cover nightly work |
| Frontend | Django templates, htmx 2, Alpine 3, Tailwind 4 standalone CLI | No Node build service in production |
| Terminal | @xterm/xterm 6 | |
| Graphs and charts | Cytoscape.js 3, ECharts 6; hand-written SVG for storage and permissions | |

Versions get pinned with a lock file in Milestone 1, after compatibility is tested together.

## Curriculum updates

`curriculum/*.yaml` is imported into the database as a new immutable `CurriculumVersion`. A new exam
version adds a file and a mapping from old skills to new. History stays linked to the version it was
earned under.

## Decisions worth your attention

| Decision | Alternative | Why |
|---|---|---|
| Deterministic review ladder | FSRS library | Explainable and testable; FSRS is built around flashcard recall, not multi-step tasks. Logged data allows a later comparison |
| Evidence is append-only; mastery is derived | Stored counters | Policy changes can be replayed without losing history |
| Skills unlock at "Independent", not "Mastered" | Require mastery | The graph is 10 levels deep and mastery takes over 7 days, so strict gating would cost months |
| Lab slice before the learning engine | Original milestone order | See [roadmap](roadmap.md) |
