"""Grading real guests: untouched, wrong, partial, alternative and reference solutions.

Each scenario runs on its own AlmaLinux machine. Commands are typed on the console as
root, standing in for the learner; grading then goes through the application's own path
(job, lab service, guest agent, reboot).
"""
import json
import os
from pathlib import Path

import pytest

from apps.exercises import services as exercises
from apps.grading import services as grading
from apps.grading.models import Evidence
from apps.labs.providers import get_provider
from apps.labs.providers.base import VMRef
from apps.labs.providers.libvirt import LibvirtProvider

from .console import Console

pytestmark = [pytest.mark.django_db, pytest.mark.virtualization]
SEED = 7
RECORD = os.environ.get("RHCSA_RECORD_FACTS", "")  # keep the guests' answers for the fast tests


class Guest:
    def __init__(self, user, family, level, scenario):
        self.user = user
        self.attempt = exercises.start(user, "independent", family, level, scenario=scenario, seed=SEED)
        assert self.attempt.setup_state == "ready", self.attempt.setup_detail
        self.exercise = exercises.exercise_for(self.attempt)
        self.lab = self.attempt.lab
        assert self.lab.baseline, "the starting state was not recorded"
        self.console = None
        self.seen: list = []
        self.states: dict = {}

    def record(self, label, result):
        self.states[label] = {"kind": result.kind, "facts": list(self.seen), "status": result.status,
                              "passed": result.passed, "earned": result.earned, "possible": result.possible,
                              "persistence": result.persistence,
                              "results": {r["key"]: r["status"] for r in result.results}}
        target = Path(RECORD)
        target.mkdir(parents=True, exist_ok=True)
        name = f"{self.attempt.family}-{self.attempt.scenario}.json"
        self.lab.refresh_from_db()
        target.joinpath(name).write_text(json.dumps(
            {"family": self.attempt.family, "level": self.attempt.level, "scenario": self.attempt.scenario,
             "seed": SEED, "baseline": self.lab.baseline, "states": self.states}, indent=1, sort_keys=True) + "\n")

    def shell(self):
        if self.console is None:
            self.console = Console.over(get_provider().open_console(VMRef(str(self.lab.id), "server"), "serial"))
            self.console.login("root", self.lab.login_password, timeout=600)
        return self.console

    def close(self):
        if self.console:
            self.console.close()
            self.console = None

    def run(self, *commands):
        for command in commands:
            status, output = self.shell().run(command, timeout=600)
            assert status == 0, f"{command}: {output}"

    def grade(self, label, kind="final"):
        if kind == "final" and self.exercise.needs_reboot:
            self.close()  # the machine restarts
        self.seen.clear()
        result = grading.submit(self.user, self.attempt, kind)
        if RECORD:
            self.record(label, result)
        bad = {r["key"]: f"{r['status']}: {r['observed']}" for r in result.results if r["status"] != "pass"}
        print(f"\n  [{label}] {result.status} passed={result.passed} {result.earned}/{result.possible} "
              f"persistence={result.persistence} {bad}", flush=True)
        return result

    def untouched(self):
        result = self.grade("untouched", "check")
        assert result.status == "graded" and not result.passed
        assert any(r["status"] == "fail" and r["mandatory"] for r in result.results)
        assert not any(r["status"] == "error" for r in result.results)
        assert not result.critical, "doing nothing is not a critical failure"
        assert result.earned == 0, "marks for doing nothing"
        return result

    def passes(self, label):
        result = self.grade(label)
        assert result.status == "graded" and result.passed, result.results
        assert result.earned == result.possible > 0
        assert result.persistence == ("persisted" if self.exercise.needs_reboot else "not_required")
        return result

    def fails(self, label, *keys, kind="final"):
        result = self.grade(label, kind)
        assert result.status == "graded" and not result.passed
        failed = {r["key"] for r in result.results if r["status"] == "fail"}
        for key in keys:
            assert any(f.startswith(key) for f in failed), (key, failed)
        return result

    def users(self):
        return [u["name"] for u in self.exercise.setup.get("users", [])]

    def group(self):
        return self.exercise.setup["groups"][0]


@pytest.fixture
def guest(user, curriculum, real_provider, monkeypatch):
    made = []
    collect = LibvirtProvider.collect_facts

    def collect_and_keep(self, ref, probe):
        facts = collect(self, ref, probe)
        if made:
            made[-1].seen.append(facts)
        return facts

    monkeypatch.setattr(LibvirtProvider, "collect_facts", collect_and_keep)

    def build(family, level, scenario):
        made.append(Guest(user, family, level, scenario))
        return made[-1]

    yield build
    for item in made:
        item.close()


def reference(g):
    return [c for c in g.exercise.reference]


def test_build(guest):
    g = guest("permissions", 1, "build")
    g.untouched()
    g.run(*reference(g)[:2])
    partial = g.fails("partial", "owner:", "mode:")
    assert 0 < partial.earned < partial.possible
    g.run(*reference(g)[2:])
    g.passes("reference")
    assert Evidence.objects.filter(user=g.user, first_outcome="failed").exists()  # the first result is kept
    g.run("systemctl stop rhcsa-lab-agent")
    silent = g.grade("agent stopped")
    assert silent.status == "incomplete" and not silent.passed and silent.earned == silent.possible == 0
    g.run("systemctl start rhcsa-lab-agent")
    g.passes("agent back")


def test_tighten(guest):
    g = guest("permissions", 1, "tighten")
    g.untouched()
    path = g.exercise.setup["files"][0]["path"]
    g.run(f"cp {path} /root/keep", f"echo changed > {path}", *reference(g))
    lost = g.fails("data overwritten", "data:")
    assert lost.critical
    g.run(f"cp /root/keep {path}")
    g.passes("reference")


def test_team_file(guest):
    g = guest("permissions", 2, "team-file")
    g.untouched()
    directory, path = g.exercise.setup["dirs"][0]["path"], g.exercise.setup["files"][0]["path"]
    editor = g.users()[0]
    g.run(*reference(g))
    g.run(f"chmod 0644 {path}", f"chmod 0755 {directory}")
    g.fails("open to everyone", "no-other", "access:")
    g.run(f"chown {editor}:{g.group()} {directory} {path}", f"chmod 0750 {directory}", f"chmod 0640 {path}")
    g.passes("alternative ownership")


def test_drop_box(guest):
    g = guest("permissions", 2, "drop-box")
    g.untouched()
    directory = g.exercise.setup["dirs"][0]["path"]
    g.run(f"chgrp {g.group()} {directory}", f"chmod 2770 {directory}", f"touch {directory}/mine")
    no_sticky = g.fails("no sticky bit", "dropbox:protect")
    assert [r["key"] for r in no_sticky.results if r["status"] == "fail"] == ["dropbox:protect"]
    g.run(f"chmod u=rwx,g=rwxs,o= {directory}", f"chmod +t {directory}")
    g.passes("symbolic alternative")
    g.run(f"test \"$(ls -A {directory})\" = mine")  # the behaviour test left nothing behind
    g.run(f"test \"$(stat -c %a {directory})\" = 3770", "! findmnt -rn | grep -q rhcsa-probe")


def test_blocked_parent(guest):
    g = guest("permissions", 3, "blocked-parent")
    g.untouched()
    directory = g.exercise.setup["dirs"][0]["path"]
    g.run(f"chmod o+x {directory}")
    g.fails("opened to other", "no-other")
    g.run(f"chmod o-x {directory}", *reference(g))
    g.passes("reference")
    g.run(f"chmod g-x {directory}", f"chgrp root {directory}", f"setfacl -m g:{g.group()}:x {directory}")
    g.passes("ACL alternative")


def test_missing_member(guest):
    g = guest("permissions", 3, "missing-member")
    g.untouched()
    reader = g.users()[0]
    old = g.exercise.setup["users"][0]["groups"][0]
    team = g.exercise.setup["groups"][0]
    g.run(f"usermod -G {team} {reader}")
    replaced = g.fails("groups replaced", "groups:")
    assert replaced.critical
    g.run(f"usermod -aG {old} {reader}")
    g.passes("repaired")
    g.run(f"gpasswd -d {reader} {team}", f"gpasswd -a {reader} {team}")
    g.passes("gpasswd alternative")


def _uuid_fstab(g, fs):
    mount = next(c for c in g.exercise.checks if c.key == "fstab").needs["mounts"][0]
    device = next(c for c in g.exercise.reference if "mkfs" in c).split()[-1]
    return (f"echo \"UUID=$(blkid -s UUID -o value {device}) {mount} {fs} defaults 0 0\" >> /etc/fstab",
            "systemctl daemon-reload")


def test_new_volume(guest):
    g = guest("lvm", 1, "new-volume")
    g.untouched()
    commands = reference(g)
    g.run(*commands[:5], f"mount {commands[3].split()[-1]} {commands[4].split()[-1]}")
    temporary = g.fails("mounted by hand", "fstab", "persisted")
    assert temporary.persistence == "temporary" and temporary.checkpoint
    g.run(*_uuid_fstab(g, "xfs"), "mount -a")
    g.passes("fstab by UUID")


def test_partitioned(guest):
    g = guest("lvm", 1, "partitioned")
    g.untouched()
    disk = "/dev/disk/by-id/virtio-disk1"
    size = next(c for c in g.exercise.reference if "mkpart" in c)
    gib = (int(size.split("MiB")[1].split()[-1]) - 1) // 1024
    rest = [c for c in g.exercise.reference[2:] if "tee" not in c and "mount -a" not in c
            and "daemon-reload" not in c]
    g.run(f"echo ',{gib}G' | sfdisk --label gpt {disk}", "udevadm settle", *rest, *_uuid_fstab(g, "ext4"),
          "mount -a")
    g.passes("sfdisk alternative")


def test_add_disk(guest):
    g = guest("lvm", 2, "add-disk")
    g.untouched()
    first, second, grow = reference(g)
    g.run(first, second, grow.replace(" -r", ""))
    short = g.fails("volume only", "fs-size", kind="check")
    assert [r["key"] for r in short.results if r["status"] == "fail"] == ["fs-size"]
    mount = next(c for c in g.exercise.checks if c.key == "fstab").needs["mounts"][0]
    g.run(f"xfs_growfs {mount}")
    g.passes("grown in two steps")


def test_within_group(guest):
    g = guest("lvm", 2, "within-group")
    g.untouched()
    (grow,) = reference(g)
    g.run(grow.replace(" -r", ""))
    g.fails("volume only", "fs-size", kind="check")
    g.run(f"resize2fs {grow.split()[-1]}")
    result = g.passes("grown in two steps")
    assert any(r["status"] == "unverifiable" for r in result.results)


def test_xfs_short_with_a_broken_boot(guest):
    g = guest("lvm", 3, "xfs-short")
    g.untouched()
    g.run(*reference(g), "echo '/dev/sdz9 /mnt/nowhere xfs defaults 0 0' >> /etc/fstab")
    broken = g.fails("bad fstab line", "persisted")
    assert broken.persistence == "boot_failed"
    console = Console.over(get_provider().open_console(VMRef(str(g.lab.id), "server"), "serial"))
    try:  # the learner's recovery: the maintenance shell on the console
        console.expect(r"Control-D to continue\): ", 120)  # the prompt is replayed on connecting
        console.send(g.lab.login_password + "\r")
        console.expect("# ", 120)
        console.send("sed -i '\\#/mnt/nowhere#d' /etc/fstab && systemctl reboot\r")
        console.expect("login: ", 900)
    finally:
        console.close()
    g.passes("repaired")


def test_ext4_short_and_destruction(guest):
    g = guest("lvm", 3, "ext4-short")
    g.untouched()
    g.run(*reference(g))
    g.passes("reference")
    device = reference(g)[0].split()[-1]
    mount = next(c for c in g.exercise.checks if c.key == "fstab").needs["mounts"][0]
    g.run(f"umount {mount}", f"mkfs.ext4 -q -F {device}", f"mount {device} {mount}")
    wiped = g.fails("file system recreated", "data:", "same-volume", kind="check")
    assert wiped.critical
