"""The preflight utility: honest statuses, and nothing that changes the host."""

import pytest

from apps.core.management.commands.preflight_app import collect
from tools import preflight


class Host(preflight.Probe):
    def __init__(self, files=None, programs=(), root=False, answers=None):
        self.files, self.programs, self.root = files or {}, set(programs), root
        self.answers, self.ran = answers or {}, []

    def read(self, path):
        return self.files.get(str(path))

    def exists(self, path):
        return str(path) in self.files

    def which(self, program):
        return f"/usr/bin/{program}" if program in self.programs else None

    def run(self, *command):
        self.ran.append(command)
        return self.answers.get(command[0], (1, ""))

    def is_root(self):
        return self.root

    def access(self, path):
        return True

    def listdir(self, path):
        return []

    def free_bytes(self, path):
        return 200 * 1024 ** 3


def arguments(tmp_path):
    args = preflight.parser().parse_args([])
    args.env_file, args.socket = str(tmp_path / "none"), str(tmp_path / "none.sock")
    args.token_file = str(tmp_path / "no-token")
    return args


def test_what_cannot_be_checked_is_not_tested_and_never_passes(tmp_path):
    report = preflight.run(arguments(tmp_path), Host())
    status = {e["id"]: e["status"] for e in report["results"]}
    for ident in ("avc", "nginx_ws", "nginx_t", "database", "images", "guest_agent", "checkpoint", "rhcsa-labd"):
        assert status[ident] == preflight.NOT_TESTED, ident
    assert set(status.values()) <= {"PASS", "FAIL", "WARNING", "NOT TESTED"}
    assert "Do not read them as passing" in preflight.render(report)


def test_the_default_run_only_asks_questions(tmp_path):
    host = Host(programs={"systemctl", "virsh", "ausearch", "nginx", "getsebool"}, root=True)
    preflight.run(arguments(tmp_path), host)
    changing = {"setenforce", "setsebool", "start", "enable", "restart", "define", "destroy", "create", "restorecon"}
    assert host.ran and not [c for c in host.ran if changing & set(c)]


@pytest.mark.parametrize(("conf", "status"), [
    (open("deploy/nginx.conf").read(), "PASS"),
    ("server { location / { proxy_pass http://127.0.0.1:8000; } }", "FAIL"),
    ("# location /ws/ { proxy_http_version 1.1; }", "FAIL"),
])
def test_nginx_websocket_configuration(conf, status):
    host = Host(files={"/conf": conf})
    assert next(preflight.nginx_checks(host, "/conf"))["status"] == status


def test_selinux_denials_are_reported_and_selinux_is_left_alone():
    denial = "type=AVC msg=audit(1): avc:  denied  { read } for comm=\"qemu-kvm\""
    host = Host(programs={"ausearch"}, root=True, answers={"ausearch": (0, denial)})
    entry = preflight.selinux_denials(host)
    assert entry["status"] == "WARNING" and "do not disable SELinux" in entry["remedy"]


@pytest.mark.django_db
def test_application_checks_name_no_secrets(settings):
    entries = {e["id"]: e for e in collect()}
    assert entries["migrations"]["status"] == "PASS"
    assert settings.SECRET_KEY not in str(entries)
