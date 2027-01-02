# Changelog

## Unreleased

### Added (Milestone 2)
- The Visualize tab lists observed accounts, groups, services, network, SELinux, firewall, file system
  and package state, and what changed since the exercise was prepared.
- Mock exam and diagnostic: several tasks on one machine, marked together after a restart, with a
  server-side clock, automatic submission, flags, confidence ratings, per-task results and a study plan.
  Lessons, journals and help are closed while an exam runs. The score is internal, not Red Hat's.
- SELinux and firewall, networking, file system and swap file, software and scheduling, SSH, NFS and
  autofs, and shell environment, editing, documentation and special-bit exercises, with lessons.
  Network profiles use a virtual interface; SSH, NFS and autofs run against the same guest, so the
  skills that need a second host cannot be mastered yet.
- Command reference examples can be typed (never run) into a free practice terminal. The exercise list
  can be narrowed to one skill. "Picture" is now "Visualize"; "Look at the machine" is now "Refresh
  system state".
- 30 running-systems and 15 shell-scripting exercises with lessons. Grading asks the guest fixed
  read-only questions and runs learner scripts inside the guest as `nobody` with a time limit.
- Kernel-argument exercises exist, but `boot.loader` mastery stays unavailable until there is a
  boot-console exercise; the coverage test names this one exception.
- 18 users and groups exercises (accounts, memberships, password ageing, locking, sudo, umask,
  skeleton files) with lessons. The collector reports password state, never the hash.
- 18 essential tools exercises (files, redirection, text, regular expressions, find, links, archives,
  manual pages) with lessons. Grading reads file text, link details and archive listings.
- Academy (navigation: Academy and Command Library): lessons with worked examples, interactive models,
  recall questions, notes, bookmarks, resume and links to graded exercises; a command library with
  part-by-part breakdowns and recall drills whose answers are compared as text, never executed. Reading
  and drills are not evidence. Covers permissions and storage so far.
- Curriculum version 2027-01-01: lab environment and verification method per objective, 14 more skills,
  and a kind for each skill (official, supporting, beyond the exam). Earlier evidence is kept.
- `curriculum_audit` finds gaps in content and regenerates the coverage documents.
- The lab image carries offline package and Flatpak repositories and shows the boot menu on the console.

### Added (Milestone 1E)
- 33 practical scenario types in two families, including swap, partitioning, repair and ACL problems.
- Adaptive Today's Session, configurable review intervals, confidence ratings, recall questions,
  reflection prompts and personal notes.
- LVM storage map and permissions explorer from observed guest facts, with what-if questions.
- Curriculum coverage page and `coverage_report` command; dashboard charts and mastery map.
- `tools/preflight.py`; upgrade and rollback instructions.

### Changed
- Grading engine 1.1: critical requirements block a pass, no double penalty, pre-reboot evidence kept.
- Mistake statuses replace open/resolved.
- Workspace: Grading, Picture and Learn tabs; one form for submit and check; other actions under "More".
- Opening the picture makes an attempt assisted.

### Added (Milestone 1D)
- Grading of the real guest state for all permissions and LVM scenarios, with weighted, mandatory,
  guard and critical requirements, partial credit and per-requirement feedback by mode.
- Reboot verification with a pre-grading checkpoint, emergency-mode detection and recovery options.
- Submission history and comparison, evidence, mastery states, Mistake Journal, Review Queue, dashboard
  measures, exam-conditions mode.
- labd verbs `collect_facts` and `boot_state`; guest collector.

### Changed
- The within-group LVM exercise now states that the volume stays mounted persistently (its checks already
  required it).
- Channel requests are locked per machine instead of per host.

### Added (Milestone 1C)
- Browser terminal (xterm.js): serial and two virtio consoles per machine over an authenticated WebSocket,
  one-time tickets, revocation, limits, reconnection with screen recovery, resize, settings, full screen.
- Practice exercises: file permissions and LVM, three levels, randomised scenarios, prepared inside the
  guest from a validated description; reference solutions verified on real guests.
- Guided, independent and free practice modes; five-level hints; recall checkpoints; conceptual permission
  and storage diagrams; attempt history.
- Practice workspace with resizable and collapsible panels, focus mode and a mobile layout.
- Study time from real activity; idle warning, "keep working" and breaks.
- `tools/prepare_image.py` to build a lab image with the packages exercises need.

### Changed
- Dashboard: recommended next action first, real study hours, coverage table folded away.
- Knowledge map wraps to the screen width and sizes to its content.
- Guests gain two virtio consoles and an agent channel; recreate labs made before this version.
- SQLite (development and tests) waits for locks instead of failing.
- New dependency: `websockets`.

### Added (Milestone 1B)
- `labd` lab service and `LibvirtProvider`: registered base images, overlays, isolated per-lab networks,
  first-boot setup, checkpoints, reset, destroy and orphan cleanup.
- Database-backed lab jobs and `manage.py lab_worker`; resource profiles; lab topology templates.
- Platform page, job progress, retry and cancel.
- Fedora installer, units, one-command real-host test, report sanitizer, image and troubleshooting guides.

### Changed
- Skills are never locked; prerequisites only guide recommendations.
- Knowledge map redesigned (focus, category, overview, list; full screen).
- Dashboard separates study time, completion, proficiency, mastery, retention and readiness.
- Storage lab has two spare disks (10 and 5 GiB).
- The cleanup timer is replaced by the worker's sweep; `cleanup_labs` remains.


### Added (Milestone 1A)
- Django 5.2 application: authentication, learner profile, settings, dashboard, today's session layout.
- Curriculum import, browser, objective and skill pages, interactive prerequisite map.
- Virtualization provider interface, development test double, lab management and cleanup.
- Read-only host readiness script and web view; Fedora integration test package.
- Deployment files, dark and light themes, unit, PostgreSQL and browser tests.

### Changed
- Removed a non-breaking space from one objective's text (RS-05).
- Curriculum logic moved to `apps/curriculum/data.py`; `tools/curriculum.py` uses it.
- `requirements-tools.txt` replaced by hash-locked `requirements.txt` and `requirements-dev.txt`.
- Roadmap reordered as approved.

### Added
- Milestone 0 design documents.
- EX200 (RHEL 10) objectives, verified 2026-12-29, and a proposed skill graph.
- Curriculum validator, coverage matrix generator and tests.
