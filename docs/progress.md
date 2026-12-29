# Development progress

## Status by area

| Status | Items |
|---|---|
| **Implemented and tested** | Sign-in with throttling; profile, qualifications, availability, exam target, preferences; dashboard with honest empty states; curriculum import and browser; objective and skill pages; knowledge map; themes and responsive layout; lab lifecycle service with ownership, limits and cleanup (on the test double); readiness report upload and display |
| **Implemented, awaiting integration testing** | Host readiness checks on real Fedora; `tools/integration.sh` there; systemd units, Nginx config, Fedora install steps |
| **Partially implemented** | Start Today's Session (splits your time into blocks and shows the first skills; no adaptive plan); skill states (vocabulary and unlock rule only); `LibvirtProvider` (interface only) |
| **Planned** | labd, terminal, exercises, hints, grading, evidence, mastery, reviews, mistakes, visualizers, mock exams, analytics |
| **Blocked** | 1B verification: needs your host, readiness report and RHEL 10 media |

## Milestone 1A (2026-12-29, awaiting review)

Screenshots are in [screenshots/](screenshots/). Test evidence is in [testing-report.md](testing-report.md).

### Limitations

- Labs are simulated. There is no terminal, exercise or grading.
- No study time, attempts or progress is recorded yet.
- Single application process (login throttle is in memory).
- The cleanup timer is provided but has not run under systemd.
- Lab operations run inside the web request and hold a row lock. Real VM creation is slow, so 1B must
  move them to labd jobs.

## Plan for Milestone 1B

1. **Inputs from you:** readiness report; same machine or separate KVM host; RHEL 10 DVD ISO (or agree to
   start on AlmaLinux 10 and recertify later).
2. **labd:** a small service using libvirt-python, JSON over a Unix socket, fixed verbs matching the
   provider interface, long operations as jobs, its own systemd unit and account.
3. **Images:** Kickstart build of a read-only golden image; per-lab overlays and spare disks.
4. **Isolation:** one non-forwarding network per lab; host firewall rules; quotas; only resources tagged
   with a lab ID can be changed; reconciliation that removes orphans.
5. **`LibvirtProvider`:** client for labd, including remote access over a forwarded socket.
6. **Spikes that decide 1C and 1D:** SSH over vsock on RHEL 10, GRUB and recovery on the serial console,
   checkpoints with UEFI, unprivileged versus system libvirt.
7. **Tests:** protocol and path-safety unit tests here with a fake libvirt; `virtualization`-marked
   lifecycle and isolation tests on your host, added to the integration package.

Done when your host can create, start, checkpoint, restore and destroy a lab from the web page, and the
isolation tests pass.

## Decisions needed

1. Same machine or separate KVM host?
2. Start the image on AlmaLinux 10 if RHEL media is delayed?
3. After 1D, pull mock exams and task templates ahead of visualizations, given February?

## Milestone 0 (approved)

Design documents, 62 verified objectives, 97 proposed skills, coverage generator. Approved with the lab
work moved ahead of the learning engine, unlocking at Independent, Django 5.2 LTS, and no Redis or Celery yet.
