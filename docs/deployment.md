# Installation and deployment

Status: **the Fedora installer and units are untested on Fedora.** The development steps and a production-mode run (PostgreSQL, Uvicorn) were executed on Ubuntu
24.04. **The Fedora, systemd and Nginx steps have not been run yet.**

## Preflight

After installing (and after every upgrade), run one command from the checkout:

```bash
sudo python3 tools/preflight.py
```

It reports every check as PASS, FAIL, WARNING or NOT TESTED and changes nothing. NOT TESTED means the
check did not run (no root, no service yet, or it needs a virtual machine): it is not a pass. It covers CPU
virtualization, KVM, libvirt, QEMU, memory, disk, packages, SELinux and today's denials, the Nginx
WebSocket block, services, Django settings, PostgreSQL, migrations, the job queue, labd and registered
images. Guest agent and checkpoint/restore need a machine, so only the integration run verifies them:

```bash
sudo python3 tools/preflight.py --integration
```

That runs `tools/virtualization_test.sh`, which creates and destroys its own test machines.

## Check the host first

Before installing anything, the smaller host assessment. Read-only; it installs and changes nothing. Connecting to libvirt may start its socket-activated daemon.

```bash
python3 tools/host_readiness.py --output readiness.json
```

## Development (any Linux, no KVM needed)

Labs are simulated and labelled as such, and jobs run inline, so no worker is needed.

```bash
python3 -m venv .venv
```

```bash
.venv/bin/pip install --require-hashes -r requirements.txt
```

```bash
.venv/bin/python manage.py migrate
```

```bash
.venv/bin/python manage.py import_curriculum
```

```bash
.venv/bin/python manage.py createsuperuser
```

```bash
.venv/bin/python manage.py runserver
```

Open <http://127.0.0.1:8000/>, then set your exam date and availability under Settings.

`runserver` does not serve WebSockets. That does not matter with simulated labs, which have no terminal.

### Development with real machines

On a machine with libvirt and a registered [prepared image](base-images.md), run the lab service and serve
the app with Uvicorn so that terminals work:

```bash
DJANGO_SETTINGS_MODULE=config.settings.development RHCSA_PROVIDER=libvirt .venv/bin/uvicorn config.asgi:application --host 127.0.0.1 --port 8000
```

The lab service socket and token are taken from `RHCSA_LABD_SOCKET` and `RHCSA_LABD_TOKEN_FILE`.

## Fedora, production mode

One machine runs the web application, the worker, labd and the virtual machines.

### Hardware

| | Minimum | Recommended |
|---|---|---|
| CPU | x86-64-v3 with VT-x or AMD-V enabled in firmware, 4 cores | 8 threads or more |
| Memory | 8 GB (Low profile, one lab) | 16 GB; 32 GB for multi-machine labs |
| Storage | 60 GB free SSD | 150 GB |

These are estimates from the configured limits, not measurements.

### 1. Application

Install packages and create the service user (not in the `libvirt` group):

```bash
sudo dnf install git python3 postgresql-server nginx
```

```bash
sudo useradd --system --home-dir /opt/rhcsa --shell /sbin/nologin rhcsa
```

```bash
sudo postgresql-setup --initdb
```

```bash
sudo systemctl enable --now postgresql
```

```bash
sudo -u postgres createuser --pwprompt rhcsa
```

```bash
sudo -u postgres createdb -O rhcsa rhcsa
```

If password logins over 127.0.0.1 are refused, set the method for that line in
`/var/lib/pgsql/data/pg_hba.conf` to `scram-sha-256` and reload PostgreSQL.

Put the code in `/opt/rhcsa` (owned by root), build the virtualenv there as above, then create the
configuration from [.env.example](../.env.example):

```bash
sudo install -D -m 0640 -g rhcsa .env.example /etc/rhcsa/env
```

```bash
sudoedit /etc/rhcsa/env
```

Run management commands with that configuration:

```bash
sudo sh -c 'cd /opt/rhcsa && set -a && . /etc/rhcsa/env && set +a && .venv/bin/python manage.py migrate && .venv/bin/python manage.py import_curriculum && .venv/bin/python manage.py collectstatic --noinput && .venv/bin/python manage.py createsuperuser'
```

### 2. Lab service

The installer adds the packages, the `rhcsa-labd` account, the token, SELinux labels and the service.
Run it from the checkout:

```bash
sudo ./deploy/install-labd.sh
```

### 3. Base image and check

Get an image as described in [base-images.md](base-images.md), register it, then:

```bash
sudo labd-admin check
```

### 4. Services

```bash
sudo cp deploy/rhcsa-web.service deploy/rhcsa-worker.service /etc/systemd/system/
```

```bash
sudo systemctl daemon-reload
```

```bash
sudo systemctl enable --now rhcsa-web.service rhcsa-worker.service
```

If you installed the 1A cleanup timer, remove it (the worker now does this):

```bash
sudo systemctl disable --now rhcsa-cleanup.timer
```

```bash
sudo rm -f /etc/systemd/system/rhcsa-cleanup.service /etc/systemd/system/rhcsa-cleanup.timer
```

### 5. Test on real hardware

```bash
sudo ./tools/virtualization_test.sh
```

It creates disposable machines under a test-only name, never touches others, and writes a sanitized
report to `integration-results/`. See [troubleshooting.md](troubleshooting.md).

### 6. Web server

A self-signed certificate for use on this machine (your browser will warn once):

```bash
sudo openssl req -x509 -newkey rsa:2048 -nodes -days 365 -subj /CN=rhcsa.home.arpa -addext subjectAltName=DNS:rhcsa.home.arpa -keyout /etc/pki/tls/private/rhcsa.key -out /etc/pki/tls/certs/rhcsa.crt
```

```bash
echo '127.0.0.1 rhcsa.home.arpa' | sudo tee -a /etc/hosts
```

For Nginx, create a certificate for your host name (or use the one above), copy [deploy/nginx.conf](../deploy/nginx.conf) to
`/etc/nginx/conf.d/rhcsa.conf`, allow Nginx to connect to the app, and open the port to your own network only:

```bash
sudo setsebool -P httpd_can_network_connect on
```

```bash
sudo systemctl enable --now nginx
```

```bash
sudo firewall-cmd --permanent --add-service=https
```

```bash
sudo firewall-cmd --reload
```

## Upgrading to 1D

The application and labd must be updated together (two new labd verbs). Run migrations, restart the web
service, the worker and labd, and end any lab that was created before the upgrade. No new packages, image
changes or settings are needed: the collector is sent into the guest when grading runs, and uses
`python3`, `lvm2`, `acl` and `util-linux`, which the prepared image already has.

Grading needs the background worker (as in production); with inline jobs, as in development settings, the
Submit request waits for the whole grading, including a reboot.

## Upgrading to 1E

Take a backup and note the running commit before anything else (you need both to roll back):

```bash
pg_dump -h 127.0.0.1 -U rhcsa -Fc rhcsa > rhcsa-before-1e.dump
```

```bash
git rev-parse HEAD
```

Then stop the services, end running labs, pull, and update. The database gains columns and tables
(`accounts 0002`, `exercises 0003` and `0004`, `grading 0002` and `0003`); no packages or image changes are
needed. labd must be reinstalled, because the collector and the exercise setup are part of it.

```bash
sudo systemctl stop rhcsa-web rhcsa-worker
```

```bash
git pull
```

```bash
sudo ./deploy/install-labd.sh
```

Reinstall requirements, then run `migrate`, `import_curriculum` and `collectstatic` as in "Application"
above, start both services and run the preflight.

## Upgrading to Milestone 2

Back up the database and note the commit, as for 1E. Then stop the services, end running labs, pull,
reinstall requirements, run `migrate` (`academy`, and `exercises 0006` and `0007`), `import_curriculum` and
`collectstatic`, and run `sudo ./deploy/install-labd.sh`.

**Build and register a new base image** with `tools/prepare_image.py` (see [base images](base-images.md)):
the new exercises need the extra packages and the offline package and Flatpak repositories. Labs made from
the old image cannot run them.

The background worker is what ends a practice exam whose time has run out, so it must be running.
Under development settings (no worker) an expired exam is submitted when its page or clock is next requested.

Expected checks on the Fedora host: `sudo ./tools/virtualization_test.sh` passes; then one exercise from each
area and one short practice exam, graded in the browser. None of this has been run on Fedora or KVM.

## Rolling back

Put the code and the database back together; an older application must not run against the newer schema.
Study recorded after the backup is lost.

```bash
sudo systemctl stop rhcsa-web rhcsa-worker
```

```bash
git checkout <the commit you noted>
```

```bash
sudo -u postgres pg_restore --clean --if-exists -d rhcsa rhcsa-before-1e.dump
```

```bash
sudo ./deploy/install-labd.sh
```

Run `collectstatic`, start the services, and run the preflight. `pg_restore --clean` removes only objects that
are in the dump; the extra 1E tables stay unused and are harmless.

## Updating

Pull, reinstall requirements, then run `migrate`, `import_curriculum` and `collectstatic`, and run `sudo ./deploy/install-labd.sh`,
and restart `rhcsa-web` and `rhcsa-worker`.

**Updating to 1C:** the requirements add `websockets`; `migrate` adds the terminal and exercise tables;
copy the new `rhcsa-web.service` and `nginx.conf` (terminals need the `/ws/` block); rerun
`install-labd.sh`; and register a [prepared image](base-images.md). Labs created before the update have no
extra consoles or guest agent: end them and create new ones. Back up first with `pg_dump rhcsa`. Automated backup and restore is Milestone 9.
