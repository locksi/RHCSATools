# Changelog

## Unreleased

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
