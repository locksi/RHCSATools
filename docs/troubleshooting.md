# Troubleshooting the lab host

Start with the preflight, which points at the failing part:

```bash
sudo python3 tools/preflight.py
```

Then these three:

```bash
sudo labd-admin check
```

```bash
journalctl -u rhcsa-labd -n 100 --no-pager
```

```bash
journalctl -u rhcsa-worker -n 100 --no-pager
```

| Symptom | Likely cause and fix |
|---|---|
| "Cannot reach labd" | `systemctl status rhcsa-labd`; the web and worker users must be in group `rhcsa-clients` (restart their services after adding) |
| "Cannot read the labd token file" | Same group membership; `/etc/rhcsa/labd.token` is `root:rhcsa-clients` mode 0640 |
| "Cannot connect to libvirt" | `systemctl status virtqemud.socket`; `rhcsa-labd` must be in group `libvirt` |
| "Permission denied" opening a disk | SELinux label: `sudo restorecon -R /var/lib/rhcsa-labd`; check `sudo ausearch -m avc -ts recent` |
| Operations stay "Queued" | The worker is not running: `systemctl status rhcsa-worker` |
| "did not reach a login prompt" | Image has no serial console or cloud-init; test with `sudo virsh console <name>` while the job runs |
| Terminal stays "connecting" or closes at once | Uvicorn (not `runserver`) must serve the app; behind Nginx the `/ws/` block is needed; the address in the browser must be in `RHCSA_ALLOWED_HOSTS` |
| Terminal is blank | Press Enter: the login prompt was printed before you connected |
| Window size wrong inside the guest | The guest agent: `systemctl status rhcsa-lab-agent` in the lab |
| "cannot run the exercise: the command ... is not installed" | The base image lacks packages: build a [prepared image](base-images.md) |
| "Not enough free memory" | Close other programs or choose the Low resource profile |
| "host limit" errors | Ceilings in `/etc/rhcsa/labd.toml`; restart labd after editing |

## Grading

| Symptom | Likely cause and fix |
|---|---|
| "could not be fully graded" | The guest agent did not answer: `systemctl status qemu-guest-agent` in the guest (console). Nothing was counted; submit again |
| Every submission errors right after an upgrade | labd is older than the application (no `collect_facts`): restart `rhcsa-labd` |
| Persistence "error" | No login prompt within `RHCSA_BOOT_TIMEOUT_SECONDS`; look at the console, raise it on slow hosts |
| Grading stays queued | The worker is not running: `systemctl status rhcsa-worker` |

## Visualizers and adaptive features

| Symptom | Likely cause and fix |
|---|---|
| "Look at the machine" stays on "Reading" | The worker is not running, or another job holds the lab |
| Map shows "mount state unknown" | The observation predates the upgrade, or labd was not reinstalled: look again |
| Picture labelled "Stale" | The machine was reset or restored since that observation: look again |
| `migrate` fails after a rollback | Restore the database dump taken with the older code (see deployment.md) |

## Cleanup

In the application: Practice lab → Platform → Clean up now. On the host, to destroy every lab
(images are kept; shows a dry run without `--yes`):

```bash
sudo labd-admin purge --yes
```

To remove the service completely:

```bash
sudo systemctl disable --now rhcsa-labd rhcsa-worker
```

```bash
sudo labd-admin purge --yes && sudo rm -rf /var/lib/rhcsa-labd /opt/rhcsa-labd /etc/rhcsa/labd.toml /etc/rhcsa/labd.token /usr/local/sbin/labd-admin /etc/systemd/system/rhcsa-labd.service
```

labd only changes virtual machines and networks that carry its own `rhl-` name and metadata.
