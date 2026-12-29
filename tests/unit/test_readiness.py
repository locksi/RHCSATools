import json
import runpy
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.labs import readiness
from apps.labs.models import HostReadinessReport

ROOT = Path(__file__).resolve().parents[2]
GIB = 1024 ** 3


class FakeFedora(readiness.Probe):
    """A healthy host; individual tests break one thing."""

    flags = readiness.V2_FLAGS | readiness.V3_FLAGS | {"vmx"}
    memory_gib = 31
    free_gib = 500
    missing: tuple = ()
    commands: list

    def __init__(self, **changes):
        self.commands = []
        self.__dict__.update(changes)

    def read(self, path):
        return {
            "/proc/cpuinfo": "processor: 0\nflags\t\t: " + " ".join(self.flags),
            "/proc/meminfo": f"MemTotal: {self.memory_gib * 1024 ** 2} kB\n"
                             f"MemAvailable: {self.memory_gib * 1024 ** 2} kB\n",
            "/proc/net/route": "Iface Destination\neth0 00000000 0101A8C0",
            "/etc/os-release": 'ID=fedora\nPRETTY_NAME="Fedora Linux"',
            "/sys/fs/selinux/enforce": "1",
        }.get(path)

    def exists(self, path):
        return path not in self.missing

    def access(self, path):
        return True

    def listdir(self, path):
        return ["eth0", "lo"]

    def which(self, program):
        return None if program in self.missing else f"/usr/bin/{program}"

    def run(self, *command):
        self.commands.append(command)
        return 0, "default"

    def free_bytes(self, path):
        return self.free_gib * GIB

    def arch(self):
        return "x86_64"

    def groups(self):
        return {"libvirt"}

    def is_root(self):
        return False

    def python_version(self):
        return (3, 13, 0)


def status(report, check_id):
    return next(r["status"] for r in report["results"] if r["id"] == check_id)


def test_healthy_host_is_ready():
    report = readiness.run_checks(FakeFedora())
    assert report["verdict"] == "ready", [r for r in report["results"] if r["status"] != "pass"]


@pytest.mark.parametrize("changes, check_id, expected", [
    ({"flags": readiness.V2_FLAGS | {"svm"}}, "x86_64_v3", "fail"),
    ({"flags": readiness.V2_FLAGS | readiness.V3_FLAGS}, "virt_ext", "fail"),
    ({"missing": ("/dev/kvm",)}, "kvm_device", "fail"),
    ({"missing": ("virsh",)}, "virsh", "fail"),
    ({"missing": ("xorriso",)}, "tool_xorriso", "fail"),
    ({"memory_gib": 4}, "memory_total", "fail"),
    ({"memory_gib": 12}, "memory_total", "warn"),
    ({"free_gib": 20}, "storage", "fail"),
    ({"free_gib": 60}, "storage", "warn"),
])
def test_each_problem_is_detected(changes, check_id, expected):
    report = readiness.run_checks(FakeFedora(**changes))
    assert status(report, check_id) == expected
    assert report["verdict"] == ("not_ready" if expected == "fail" else "ready_with_warnings")


def test_only_query_commands_are_run():
    probe = FakeFedora()
    readiness.run_checks(probe)
    assert probe.commands
    for command in probe.commands:
        if command[0] == "virsh":
            assert "--readonly" in command
            assert {"version", "net-list"} & set(command)
        elif command[0] == "/usr/bin/python3":
            assert command[1:] == ("-I", "-c", "import libvirt")
        else:
            assert command[:2] == ("systemctl", "is-active")


def test_report_holds_no_interface_names_or_addresses():
    text = json.dumps(readiness.run_checks(FakeFedora()))
    assert "eth0" not in text and "0101A8C0" not in text


def test_parse_report_recomputes_the_verdict():
    report = readiness.run_checks(FakeFedora(missing=("/dev/kvm",)))
    report["verdict"], report["extra"] = "ready", "x" * 10
    parsed = readiness.parse_report(report)
    assert parsed["verdict"] == "not_ready" and "extra" not in parsed


@pytest.mark.parametrize("data", [
    [], {}, {"schema": 1, "results": []}, {"schema": 2, "results": [{}]},
    {"schema": 1, "results": [{"status": "great"}]},
    {"schema": 1, "results": [{"status": "pass", "title": 3}]},
    {"schema": 1, "results": [{"status": "pass"}] * 201},
])
def test_parse_report_rejects_junk(data):
    with pytest.raises(ValueError):
        readiness.parse_report(data)


def test_script_writes_nothing_unless_asked(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    main = runpy.run_path(str(ROOT / "tools" / "host_readiness.py"))["main"]
    assert main([]) in (0, 1)
    assert list(tmp_path.iterdir()) == []
    assert main(["--output", "r.json", "--json"]) in (0, 1)
    assert readiness.parse_report(json.loads((tmp_path / "r.json").read_text()))


@pytest.mark.django_db
def test_upload_and_view(auth_client):
    payload = json.dumps(readiness.run_checks(FakeFedora())).encode()
    auth_client.post(reverse("labs:host_upload"), {"report": SimpleUploadedFile("r.json", payload)})
    saved = HostReadinessReport.objects.get()
    assert (saved.source, saved.verdict) == ("uploaded", "ready")
    assert "/dev/kvm is available" in auth_client.get(reverse("labs:host")).content.decode()


@pytest.mark.django_db
@pytest.mark.parametrize("payload", [b"not json", b"\xff\xfe", b"{}", b" " * 200_001])
def test_bad_uploads_are_refused(auth_client, payload):
    auth_client.post(reverse("labs:host_upload"), {"report": SimpleUploadedFile("r.json", payload)})
    assert not HostReadinessReport.objects.exists()


@pytest.mark.django_db
def test_uploaded_text_is_escaped(auth_client):
    report = readiness.run_checks(FakeFedora())
    report["results"][0]["title"] = "<script>alert(1)</script>"
    auth_client.post(reverse("labs:host_upload"),
                     {"report": SimpleUploadedFile("r.json", json.dumps(report).encode())})
    assert b"<script>alert" not in auth_client.get(reverse("labs:host")).content


@pytest.mark.django_db
def test_local_check_is_stored(auth_client):
    auth_client.post(reverse("labs:host_check"))
    assert HostReadinessReport.objects.get().source == "local"


