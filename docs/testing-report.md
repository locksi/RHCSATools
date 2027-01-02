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

The 1C guest tests need a [prepared image](base-images.md); the browser one also needs PostgreSQL:

```bash
RHCSA_VIRT_TESTS=1 RHCSA_VIRT_IMAGE_FILE=/path/to/alma10-rhcsa.qcow2 RHCSA_VIRT_IMAGE_DISTRO=almalinux RHCSA_VIRT_IMAGE_VERSION=10.3 .venv/bin/python -m pytest tests/virtualization -s
```

Without an installed labd (as root, throwaway service):

```bash
RHCSA_VIRT_TESTS=1 RHCSA_VIRT_IMAGE_FILE=/path/to/image.qcow2 .venv/bin/python -m pytest tests/virtualization -s
```

## Results for Milestone 2 so far, 2027-01-02 (same container; software emulation, no KVM)

| Run | Result |
|---|---|
| Unit, integration and tools (SQLite) | 1111 passed, 4 skipped |
| Simulated workflows | 124 passed |
| Browser (Chromium) | 21 passed |
| Unit, integration and simulated on PostgreSQL 16 | 1230 passed (before the later session-planning and view changes) |
| Ruff; missing migrations; curriculum audit | clean |

**Real guests** (AlmaLinux 10.3, QEMU TCG): each scenario added in Milestone 2 was prepared on a guest,
then judged untouched, after the reference solution (with a restart where required) and after a partial
solution. Their evidence is recorded in `tests/fixtures/facts/` and replayed by the unit tests. The earlier
permissions and LVM scenarios were not run again for Milestone 2. Practice exams were checked the same way
for a few seeds only. This used a development runner that starts guests directly, not libvirt and labd.

Faults found this way and fixed: marks for conditions already true at the start; a file system label read
from a stale cache; autofs mounts of the same machine not recognised; an exam task that a restart made
impossible; a directory whose own SELinux default contradicted the task.

Test changes: the screenshot and visual-tab tests use the renamed buttons; the planned-page test uses the
Challenges page (the Mock Exams placeholder is gone); the mastery audit test lists the skills that wait for a
second host or a boot-console exercise.

**Through libvirt and labd** (emulated): `test_exercises_real.py` now judges with the application's own grader
instead of each exercise's `verify` lines, which newer families only fill with a placeholder: not passed at the
start with no marks, then fully passed after the reference solution run as `student`, with a restart where
required. One scenario per family plus one Flatpak scenario was run (13 of 241): all pass. The Flatpak one
hung twice until the script's output stopped going to the serial console, which answers no terminal queries.
Running all 241 this way would take many hours and was not done. The other libvirt and browser-terminal tests
in `tests/virtualization/` were not run again.

**Practice exams:** all three sizes, two seeds each, passed by their reference solutions on guests.

**Not run:** Fedora, KVM, host SELinux, Nginx, RHEL 10.

## Results for 1E, 2027-01-01 (same container; software emulation, no KVM)

| Run | Result |
|---|---|
| All tests except virtualization, SQLite | 552 passed, 4 PostgreSQL-only skipped (before the last small fixes) |
| All tests except virtualization, PostgreSQL | 557 passed |
| `ruff check .`, `makemigrations --check` | clean |
| Every scenario on a real AlmaLinux 10.3 guest: untouched fails, partial or wrong states fail, reference passes | 33 of 33 (12 original, 21 new), over several runs |
| Browser with real guests: grading; terminal | 1 passed; 1 passed |
| Real guests: lab lifecycle and network isolation | 2 passed |
| Browser with real guests: visualizers | 1 passed: observed LVM mismatch and repair, view after reboot, predicted access equal to the guest's own answers, mobile width |
| Preflight inside the development container | 17 pass, 8 fail, 11 warning, 10 not tested; there are no Fedora services here |

Simulated or time-controlled only: the ten-step learner journey, review scheduling and mastery gates.
The guest answers in those tests are replays of facts recorded from real guests (`tests/fixtures/facts`).

### Faults found by real guests and browsers, and fixed

| Fault | Found by |
|---|---|
| Untouched machine reported as "data destroyed" when the volume was only unmounted (four scenarios) | Real guests |
| Workspace reloaded, leaving the Picture tab, after looking at the machine | Real-guest browser test |
| The explorer never showed the machine's own access answer (wrong lookup key) | Real-guest browser test |
| htmx copied `style` attributes on swaps, which the security policy refused | Real-guest browser test |
| New terminal error from two tab groups sharing a class; accessibility faults in the tabs and drawing | Browser and axe tests |
| Two identical confidence menus; identical titles in Today's session | Screenshot review |

### Test changes in 1E

- The mistake-journal assertion expects "corrected", a status that did not exist before.
- Browser tests open the "More" menu (end, reset, finish moved there) and select the Grading tab.
- Fixtures were recorded again because the collector and several scenarios changed.
- No threshold or assertion was relaxed to make a run pass.

## Results for 1D, 2026-12-29 (same container; software emulation, no KVM)

| Kind | What ran | Result |
|---|---|---|
| Unit and simulated | `pytest` on SQLite, including grading rules, service flows with real labd and a fake hypervisor, and replay of recorded guest evidence | 436 passed, 32 skipped (virtualization); on PostgreSQL 440 passed, 28 skipped |
| Real guest, grading | `test_grading_real.py`: all 12 scenarios on AlmaLinux 10.3 | 12 tests passed in 47 min; the two affected by a later fix re-run |
| Real guest, browser | `test_browser_grading.py` on PostgreSQL | Passed: submit, feedback, correction, resubmission, temporary mount detected by reboot, made persistent, passed; journal, dashboard, phone width |
| Real guest, 1C regression | `test_browser_terminal.py` and `test_exercises_real.py`, rerun after the changes | Passed (1 and 12 tests) |
| Real guest, 1B infrastructure | `test_real_host.py`, rerun because labd changed | 2 passed |

Per scenario on real guests: unsolved gets 0 marks and fails; a correct solution passes; wrong or partial
solutions fail the specific requirement. Alternatives that passed: symbolic modes, different ownership
with the same effective access, ACL instead of a mode bit, `gpasswd`, `sfdisk`, growing in two steps,
`fstab` by UUID. Also verified: mounted by hand (temporary), a bad `fstab` line (boot failed, repaired at
the emergency console, passed), stopped guest agent (nothing counted), data overwritten and file system
recreated (critical).

`tests/fixtures/facts/` holds the evidence those guests returned. Replaying it checks the rules; it is
not a guest test.

| Requested case | Where |
|---|---|
| Unsolved, reference, alternative, partial, wrong permissions or storage, missing persistence | `test_grading_real.py` |
| Reset and restore during grading, duplicate and concurrent submission | `test_grading.py` (refused, or result superseded) |
| Guest disconnection, reboot failure, missing or malformed evidence | `test_grading.py`, `test_grading_engine.py` |
| Another learner | `test_grading.py` |

Concurrency is tested as ordering on one worker, backed by database constraints; parallel requests under
load were not.

### PostgreSQL teardown warning

It recurred: `database "test_rhcsa" is being accessed by other users`, after the browser tests against real
guests. Querying `pg_stat_activity` just before the drop showed one or two **idle** connections from the
in-process web server, last used for ordinary reads; one dated from before the test's deliberate server
restart, when requests are cut off and their threads never close their connection. The number stayed at one
or two over hundreds of requests, so it is not a leak per request. No transaction is left open; only dropping
the test database is affected. The warning is left visible rather than suppressed. It did not occur in the
full suite or the other browser tests on PostgreSQL (440 passed, 28 skipped).

### Faults found by real guests and tests, and fixed

- Recording evidence crashed on a misnamed profile field; only a real submission reached it.
- Cancelling a still-queued grading left it queued for ever, blocking the attempt.
- "Grow the file system" passed on an untouched machine for one scenario (old size filled the old
  volume); it now also requires the requested size.
- A guest-channel lock shared by all machines would have stalled other labs during a collection.
- An exercise page opened while its lab was still being built hit a script error and never refreshed its
  status (present since 1C; found by the browser test).

### Test changes in 1D

`test_exercises.py` and `test_application.py`: the unused `submitted` status was replaced by
`passed`/`not_passed`, and setup now sends a second channel request (the starting-state collection).
`test_views.py` gained sample arguments for the new URLs. The fake host answers collection requests.
No assertion was weakened.

## Results for 1C, 2026-12-29 (Ubuntu 24.04 container, software emulation, no KVM)

| Layer | What it is | Result |
|---|---|---|
| Full suite on SQLite: unit, simulated, browser | No real machines | 363 passed, 19 skipped (PostgreSQL-only and opt-in real VM) |
| Unit, simulated and integration on PostgreSQL 16 | No real machines | 343 passed |
| Terminal protocol and labd console | Real labd, fake hypervisor that echoes | in the suite above |
| Workspace in Chromium on Uvicorn | Simulated provider, or the echoing fake | in the suite above |
| Reference solutions, all 12 scenarios (seed 7) | **Real AlmaLinux 10.3 guests**, emulated | 12 passed in 27 min: each unsolved at the start and solved by its reference |
| Browser to guest, end to end | Chromium, Django, WebSocket, labd, libvirt, **real AlmaLinux 10.3**, PostgreSQL | passed (below) |
| 1B libvirt lifecycle and isolation, rerun on the prepared image | Real libvirt, emulated | 2 passed |
| Fedora, KVM, SELinux on the host, systemd units, Nginx | | **not run** |
| RHEL 10 | | **not run** |

The browser-to-guest test creates the lab from the web page and then: logs in on the serial console;
checks the guest's `stty size` follows the browser; colour, history, tab completion; Ctrl+C, Ctrl+Z, Ctrl+D;
`vim`, `nano`, `less`, `man`, `top`; `sudo` and `passwd` prompts without echo; full screen; a second tab on
`hvc0`; page refresh; web server restart and reconnection; refusal of another learner; guest reboot
watched from the console; checkpoint, change and restore; reset; destroy, with open terminals losing access.
PostgreSQL reported two sessions still open while the test database was being removed; no leak was seen
when checking connections with a terminal open, closed, or across a server restart.

Reference solutions were run as root over the console. They show each exercise can be solved and that its
starting state does not already satisfy it. They are not a grader.

### Faults found by real guests and browsers, and fixed

| Fault | Effect | Fix |
|---|---|---|
| Guest agent reopened the virtio port per command | Window size changes were lost | Keep the port open; the host waits for `ok` |
| Stock cloud image lacks `vim` and `acl` | Editors missing; image preparation failed | `tools/prepare_image.py` installs them |
| Replayed history contained terminal queries from `vim` and pagers | After reconnecting, answers were typed into the shell and run as commands | labd removes queries from replayed history; the end-to-end test checks for it |
| SQLite table locks while a terminal polled | An action failed at random in development | Writers wait; tests use a file database |

The replay fault passed the first successful end-to-end run; it was found by looking at the screenshot.

### Test changes in 1C

Added to the view list test: sample arguments for the new exercise URLs. The other-learner step of the
new end-to-end test read a token from the 404 page and crashed; it now asks from a page that has one and
still requires refusal. No earlier expectation was relaxed.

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

- KVM, Fedora, SELinux, systemd units, the installer, Nginx (including its WebSocket block).
- RHEL guests. The installation-media Kickstart. The `virt-customize` package step.
- Copy and paste through the system clipboard, emergency mode and boot interruption from the browser.
- Real touch devices.
- A separate KVM host; several hosts.
- Python 3.12 for the application; browsers other than Chromium; screen readers.
