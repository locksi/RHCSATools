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

It runs everything except the browser and virtualization tests.

## Three kinds of test

| Kind | Where | What it proves |
|---|---|---|
| Unit and application | `tests/unit`, `tests/integration`, `tests/e2e` | Django behaviour, mostly on the simulated provider |
| Simulated integration (`simulated`) | `tests/simulated` | The real labd server, protocol and service logic over a socket, with a **fake hypervisor**. Proves nothing about libvirt |
| Real virtualization (`virtualization`) | `tests/virtualization` | Web request to running VM on real libvirt. Opt-in |

On the Fedora host, after [installation](deployment.md): `sudo ./tools/virtualization_test.sh`.

Without an installed labd (as root, throwaway service):

```bash
RHCSA_VIRT_TESTS=1 RHCSA_VIRT_IMAGE_FILE=/path/to/image.qcow2 .venv/bin/python -m pytest tests/virtualization -s
```

## Results for 1B, 2026-12-29 (Ubuntu 24.04 container, libvirt 10.0, QEMU 8.2)

| Run | Result |
|---|---|
| Full suite on SQLite, including browser and simulated tests | 231 passed, 6 skipped (4 PostgreSQL-only, 2 opt-in virtualization) |
| Non-browser suite on PostgreSQL 16 | 222 passed, 2 skipped, 13 deselected |
| Real libvirt: storage lab lifecycle from the web page (create, boot, hardware, checkpoint, change, restore, reset, destroy, unrelated objects unchanged) | passed |
| Real libvirt: two labs, network isolation | passed (rerun alone after fixing the test's reachability probe) |
| `ruff check .`; `python tools/curriculum.py --check` | clean; 62 objectives, 97 skills |
| Upgrade of a 1A SQLite database with an existing lab | migrated; pages load |

Both real-libvirt tests also **passed together on an AlmaLinux 10.3 GenericCloud guest** (SHA-256 checked
against the published value; 11 minutes 18 seconds). Two earlier AlmaLinux runs
failed to read the disk list: a fault in the test's console reader, which did not strip a colour code split
between two reads. Fixed; the disks were correct.

The guests were AlmaLinux 10.3 and an Ubuntu 24.04 minimal cloud image, **under software emulation**. This exercises libvirt,
qcow2, seed configuration and networking for real. It says nothing about KVM speed, Fedora, SELinux,
the systemd sandbox or Enterprise Linux guests.

A separate manual run of the lab service as an unprivileged user in the `libvirt` group (start, power
off, checkpoint, restore, twice, destroy) succeeded: libvirt returned disk ownership to the service.

### Found by real VMs, not by the fake, and fixed

| Problem | Effect |
|---|---|
| Console stream needs libvirt's event loop | Every lab would have timed out waiting for its login prompt |
| The guest did not use the first-boot seed (SATA CD-ROM, no datasource hint) | No password, host name or address; now virtio-scsi with `ds=nocloud` |

### Test changes in 1B, and why

- Tests that expected locked skills now expect open skills: requirement change.
- The storage lab expects two spare disks: requirement change.
- Readiness: `xorriso` replaces `virt-install` as a required tool, and one read-only Python import is allowed.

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

- KVM, Fedora, SELinux, systemd units, the installer, Nginx.
- RHEL guests. The installation-media Kickstart. The `virt-customize` package step.
- A separate KVM host; several hosts.
- Python 3.12 for the application; browsers other than Chromium; screen readers.
