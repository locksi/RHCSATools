#!/usr/bin/env python3
"""One command that says whether this Fedora/KVM host is ready to run the labs.

    python3 tools/preflight.py                  # read-only
    sudo python3 tools/preflight.py             # also SELinux denials, nginx -t and labd
    sudo python3 tools/preflight.py --integration   # then the disposable-VM test run

Every check is PASS, FAIL, WARNING or NOT TESTED. NOT TESTED is never a pass.
The default run changes nothing on the host and never alters SELinux or firewall settings.
Exit status: 1 if anything failed, otherwise 0.
"""
import argparse
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

from apps.labs.readiness import DEFAULT_STORAGE, Probe, run_checks  # noqa: E402
from labd.client import call  # noqa: E402
from labd.config import read_token  # noqa: E402
from labd.errors import LabdError  # noqa: E402

PASS, FAIL, WARNING, NOT_TESTED = "PASS", "FAIL", "WARNING", "NOT TESTED"
FROM_READINESS = {"pass": PASS, "fail": FAIL, "warn": WARNING, "skip": NOT_TESTED}
SERVICES = (("rhcsa-web", "Web service"), ("rhcsa-worker", "Background worker"), ("rhcsa-labd", "labd service"),
            ("postgresql", "PostgreSQL service"), ("nginx", "Nginx service"))
NGINX_NEEDS = ("location /ws/", "proxy_http_version 1.1", "proxy_set_header Upgrade $http_upgrade",
               'proxy_set_header Connection "upgrade"')


def item(ident, category, title, status, detail, remedy=""):
    return {"id": ident, "category": category, "title": title, "status": status, "detail": detail,
            "remedy": "" if status == PASS else remedy}


def host_checks(probe, storage):
    for r in run_checks(probe, storage)["results"]:
        yield item(r["id"], r["category"], r["title"], FROM_READINESS[r["status"]], r["detail"], r["remedy"])


def service_checks(probe):
    for unit, title in SERVICES:
        if not probe.which("systemctl"):
            yield item(unit, "Services", title, NOT_TESTED, "systemctl is not available")
            continue
        code, _ = probe.run("systemctl", "is-active", unit)
        yield item(unit, "Services", title, PASS if code == 0 else FAIL, "Active" if code == 0 else "Not active",
                   f"sudo systemctl enable --now {unit}; journalctl -u {unit}")


def selinux_denials(probe):
    title = "Recent SELinux denials for the labs"
    if not probe.is_root() or not probe.which("ausearch"):
        return item("avc", "SELinux", title, NOT_TESTED, "Needs root and the audit tools", "Run with sudo.")
    code, output = probe.run("ausearch", "-m", "avc", "-ts", "today")
    if code != 0 and "<no matches>" not in output:
        return item("avc", "SELinux", title, NOT_TESTED, "The audit log could not be read")
    related = [line for line in output.splitlines()
               if "avc:" in line and any(w in line for w in ("qemu", "svirt", "rhcsa", "labd", "nginx", "httpd"))]
    return item("avc", "SELinux", title, WARNING if related else PASS,
                f"{len(related)} today" if related else "None today",
                "Read: sudo ausearch -m avc -ts today. Fix labels or booleans; do not disable SELinux.")


def nginx_checks(probe, path):
    text = probe.read(path)
    title = "Nginx forwards terminal WebSockets"
    if text is None:
        yield item("nginx_ws", "Web server", title, NOT_TESTED, f"{path} not readable",
                   "Copy deploy/nginx.conf there.")
    else:
        plain = "\n".join(line.split("#")[0] for line in text.splitlines())
        plain = " ".join(plain.split())
        missing = [need for need in NGINX_NEEDS if need not in plain]
        yield item("nginx_ws", "Web server", title, FAIL if missing else PASS,
                   "Missing: " + "; ".join(missing) if missing else "Upgrade headers present",
                   "Compare with deploy/nginx.conf.")
    if probe.is_root() and probe.which("nginx"):
        code, output = probe.run("nginx", "-t")
        yield item("nginx_t", "Web server", "Nginx configuration parses", PASS if code == 0 else FAIL,
                   "nginx -t succeeded" if code == 0 else output[:200], "Run: sudo nginx -t")
    else:
        yield item("nginx_t", "Web server", "Nginx configuration parses", NOT_TESTED, "Needs root and nginx")
    if probe.which("getsebool"):
        code, output = probe.run("getsebool", "httpd_can_network_connect")
        on = output.strip().endswith("on")
        yield item("nginx_bool", "SELinux", "Nginx may connect to the application",
                   PASS if code == 0 and on else WARNING, output.strip()[:100] or "Unknown",
                   "sudo setsebool -P httpd_can_network_connect on")


def read_env(path):
    values = {}
    try:
        lines = Path(path).read_text().splitlines()
    except OSError:
        return None
    for line in lines:
        key, eq, value = line.strip().partition("=")
        if eq and not key.startswith("#"):
            values[key.strip()] = value.strip().strip("\"'")
    return values


def application_checks(env_file, python):
    env = read_env(env_file)
    why = ""
    if env is None:
        why = f"{env_file} is not readable"
    elif not Path(python).exists():
        why = f"No virtualenv at {python}"
    if not why:
        try:
            done = subprocess.run([python, str(ROOT / "manage.py"), "preflight_app"], capture_output=True,
                                  text=True, timeout=120, cwd=ROOT,
                                  env={"PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1", **env})
            results = json.loads(done.stdout.strip().splitlines()[-1])
        except (OSError, subprocess.TimeoutExpired, ValueError, IndexError):
            why = "The application check did not run; try: manage.py check"
    if why:
        for ident, title in (("django_check", "Django configuration"), ("database", "PostgreSQL connection"),
                             ("migrations", "Database migrations")):
            yield item(ident, "Application", title, NOT_TESTED, why, "Run with sudo, or pass --env-file.")
        return
    yield from results


def labd_checks(socket_path, token_file, instance):
    titles = (("labd_ready", "labd reports the host ready"), ("images", "Registered guest images"))
    try:
        token = read_token(token_file)
        report = call(socket_path, token, instance, "readiness", 15)
        images = call(socket_path, token, instance, "list_images", 20)
    except (LabdError, OSError) as exc:
        detail = getattr(exc, "message", "token file not readable")
        for ident, title in titles:
            yield item(ident, "Lab service", title, NOT_TESTED, detail, "Run with sudo once labd is running.")
        return
    yield item("labd_ready", "Lab service", titles[0][1], PASS if report["ready"] else FAIL, report["summary"],
               "sudo labd-admin check")
    yield item("kvm_used", "Lab service", "Guests run with KVM", PASS if report["virtualization"] == "kvm" else WARNING,
               report["virtualization"], "Without /dev/kvm guests run in slow software emulation.")
    prepared = [i for i in images if i.get("packages")]
    status = PASS if prepared else WARNING if images else FAIL
    yield item("images", "Lab service", titles[1][1], status,
               f"{len(images)} registered, {len(prepared)} prepared for exercises", "See docs/base-images.md.")


def needs_a_machine():
    for ident, title in (("guest_agent", "Guest agent answers inside a lab machine"),
                         ("checkpoint", "Checkpoint and restore work")):
        yield item(ident, "Needs a virtual machine", title, NOT_TESTED,
                   "The read-only run starts no machines", "sudo python3 tools/preflight.py --integration")


def run(args, probe=None):
    probe = probe or Probe()
    results = [*host_checks(probe, args.storage_path), *service_checks(probe), selinux_denials(probe),
               *nginx_checks(probe, args.nginx_conf), *application_checks(args.env_file, args.python),
               *labd_checks(args.socket, args.token_file, args.instance), *needs_a_machine()]
    return {"generated_at": dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat(), "results": results}


def render(report):
    lines = [f"RHCSA Mastery Lab preflight  ({report['generated_at']})"]
    groups = {}
    for entry in report["results"]:
        groups.setdefault(entry["category"], []).append(entry)
    for category, entries in groups.items():
        lines.append(f"\n{category}")
        for e in entries:
            lines.append(f"  {e['status']:<10} {e['title']}: {e['detail']}")
            if e["remedy"]:
                lines.append(f"             -> {e['remedy']}")
    counts = {s: sum(e["status"] == s for e in report["results"]) for s in (PASS, FAIL, WARNING, NOT_TESTED)}
    lines.append("\n" + ", ".join(f"{n} {s}" for s, n in counts.items()))
    if counts[NOT_TESTED]:
        lines.append("Checks marked NOT TESTED have not been verified. Do not read them as passing.")
    return "\n".join(lines)


def parser():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--json", action="store_true")
    p.add_argument("--output", type=Path, help="also write the JSON report here")
    p.add_argument("--storage-path", default=DEFAULT_STORAGE)
    p.add_argument("--env-file", default="/etc/rhcsa/env")
    p.add_argument("--python", default=str(ROOT / ".venv/bin/python"))
    p.add_argument("--nginx-conf", default="/etc/nginx/conf.d/rhcsa.conf")
    p.add_argument("--socket", default="/run/rhcsa-labd/labd.sock")
    p.add_argument("--token-file", default="/etc/rhcsa/labd.token")
    p.add_argument("--instance", default="default")
    p.add_argument("--integration", action="store_true",
                   help="afterwards run tools/virtualization_test.sh (creates and destroys test machines; root)")
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    report = run(args)
    print(json.dumps(report, indent=2) if args.json else render(report))
    if args.output:
        args.output.write_text(json.dumps(report, indent=2) + "\n")
    failed = any(e["status"] == FAIL for e in report["results"])
    if args.integration:
        print("\nIntegration test: disposable machines under a test-only name.", flush=True)
        failed = subprocess.call([str(ROOT / "tools/virtualization_test.sh")]) != 0 or failed
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
