# Changelog

## Unreleased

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
