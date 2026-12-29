# Testing

## Running

```bash
.venv/bin/pip install --require-hashes -r requirements-dev.txt
```

```bash
.venv/bin/python -m pytest
```

SQLite is used unless `RHCSA_DB_NAME` (with `RHCSA_DB_USER`, `RHCSA_DB_PASSWORD`, `RHCSA_DB_HOST`) points
at PostgreSQL. Tests always use `config.settings.test`, whatever your environment says.
Browser tests need Chromium (`playwright install chromium`, or set `RHCSA_CHROMIUM`) and, for the
accessibility scan, `npm install`. Without them those tests are skipped and reported.

## On the Fedora host (integration package)

1. Create a PostgreSQL role that may create databases (tests use a throwaway `test_<name>` database):

```bash
sudo -u postgres createuser --createdb --pwprompt rhcsa_test
```

2. From a checkout owned by your user:

```bash
RHCSA_DB_NAME=rhcsa_test RHCSA_DB_USER=rhcsa_test RHCSA_DB_HOST=127.0.0.1 RHCSA_DB_PASSWORD='the password' ./tools/integration.sh
```

3. Send back the `integration-results/<time>.tar.gz` it names. It holds the commit, OS and Python
   versions, the readiness report and test logs, all plain text. Read it before sending. The database
   password is removed; host names, user names and file paths may appear in logs.

It runs everything except the browser tests. **No test needs real virtualization yet**; from 1B those are
marked `virtualization`.

## Results, 2026-12-29 (Ubuntu 24.04, Python 3.13, Django 5.2.20)

| Run | Result |
|---|---|
| Full suite on SQLite, including 11 browser tests | 164 passed, 2 skipped (PostgreSQL-only concurrency) |
| Non-browser suite on PostgreSQL 16, via `tools/integration.sh` | 155 passed, 11 deselected |
| `ruff check .` | clean |
| `python tools/curriculum.py --check` | 62 objectives, 97 skills |
| Clean copy: hashed install, migrate, import, collectstatic, sign in over Uvicorn, production settings | worked |
| `check --deploy` | two warnings, HSTS subdomains and preload, left off on purpose |

## Found by testing and fixed during 1A

| Problem | Found by |
|---|---|
| Graph library's injected style blocked by the security policy | Browser tests |
| Missing favicon; banner outside a landmark; link distinguished by colour only | Browser and axe tests |
| "Default session length" setting ignored | Screenshot review |
| Selected skill's prerequisites off screen; label and wording faults | Screenshot review |
| Exported production variables broke the test run | Integration script |
| Redaction of a one-character secret mangled the summary | Integration script |

## Not tested

- Anything with a real virtual machine, libvirt or RHEL.
- Fedora, systemd units, Nginx configuration, SELinux on the host.
- Python 3.12; browsers other than Chromium; screen readers (axe and keyboard behaviour only).
- The readiness checks against a real Fedora host (tested with a fake probe and on this container).
