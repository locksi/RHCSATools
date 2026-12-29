# Installation and deployment

Status: the development steps and a production-mode run (PostgreSQL, Uvicorn) were executed on Ubuntu
24.04. **The Fedora, systemd and Nginx steps have not been run yet.**

## Check the host first

Read-only; it installs and changes nothing. Connecting to libvirt may start its socket-activated daemon.

```bash
python3 tools/host_readiness.py --output readiness.json
```

## Development (any Linux, no KVM needed)

Labs are simulated and labelled as such.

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

## Fedora, production mode

In production the provider is always `libvirt`, so labs show as unavailable until Milestone 1B.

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

Install the units:

```bash
sudo cp deploy/rhcsa-web.service deploy/rhcsa-cleanup.service deploy/rhcsa-cleanup.timer /etc/systemd/system/
```

```bash
sudo systemctl daemon-reload
```

```bash
sudo systemctl enable --now rhcsa-web.service rhcsa-cleanup.timer
```

For Nginx, create a certificate for your host name, copy [deploy/nginx.conf](../deploy/nginx.conf) to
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

## Updating

Pull, reinstall requirements, then run `migrate`, `import_curriculum` and `collectstatic`, and restart
`rhcsa-web`. Back up first with `pg_dump rhcsa`. Automated backup and restore is Milestone 9.
