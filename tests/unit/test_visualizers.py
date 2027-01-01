"""The two pictures: they must show what is there, and say so when they do not know."""
import pytest

from apps.exercises import dac, visual_panel
from apps.grading import visual

GIB = 1024 ** 3


def obj(path, mode, owner="root", group="root", kind="dir", **extra):
    return {"path": path, "mode": mode, "owner": owner, "group": group, "type": kind, "exists": True, **extra}


@pytest.mark.parametrize(("mode", "kind", "text"), [
    (0o644, "file", "-rw-r--r--"), (0o750, "file", "-rwxr-x---"), (0o3770, "dir", "drwxrws--T"),
    (0o4755, "file", "-rwsr-xr-x"), (0o1777, "dir", "drwxrwxrwt"),
])
def test_symbolic_form(mode, kind, text):
    assert dac.symbolic(mode, kind) == text


def test_only_one_class_applies_even_when_another_would_allow():
    chain = [obj("/srv/f", 0o077, owner="alice", kind="file")]
    assert not dac.evaluate("alice", [], chain, "r")["allowed"]
    assert dac.evaluate("brian", [], chain, "r")["allowed"]


def test_a_directory_without_search_stops_everything_below_it():
    chain = [obj("/srv/a", 0o700), obj("/srv/a/f", 0o666, kind="file")]
    verdict = dac.evaluate("alice", [], chain, "r")
    assert not verdict["allowed"] and "/srv/a" in verdict["reason"] and len(verdict["steps"]) == 1


def test_the_acl_mask_limits_named_entries_and_the_group():
    target = obj("/srv/f", 0o640, owner="carol", group="team", kind="file", group_obj="rw-",
                 acl=["user:alice:rw-", "mask::r--"])
    assert dac.evaluate("alice", [], [target], "r")["allowed"]
    assert not dac.evaluate("alice", [], [target], "w")["allowed"]
    assert not dac.evaluate("brian", ["team"], [target], "w")["allowed"]


def test_deleting_depends_on_the_directory_and_the_sticky_bit():
    shared = obj("/srv/drop", 0o1770, group="team")
    theirs = obj("/srv/drop/f", 0o666, owner="brian", group="team", kind="file")
    assert not dac.evaluate("alice", ["team"], [shared, theirs], "delete")["allowed"]
    assert dac.evaluate("brian", ["team"], [shared, theirs], "delete")["allowed"]
    assert dac.evaluate("alice", ["team"], [dict(shared, mode=0o770), theirs], "delete")["allowed"]


def test_root_is_not_given_execute_on_a_file_nobody_may_execute():
    assert not dac.evaluate("root", [], [obj("/srv/f", 0o600, kind="file")], "x")["allowed"]


def storage(filesystem=4, volume=4, mounted=True, listed=True, mounts=True):
    return {
        "disks": [{"name": "vdb", "type": "disk", "size": 10 * GIB, "serial": "disk1", "fstype": "LVM2_member",
                   "pttype": "", "parent": ""},
                  {"name": "vg0-data", "type": "lvm", "size": volume * GIB, "serial": "", "fstype": "xfs",
                   "pttype": "", "parent": "vdb"}],
        "pvs": [{"pv": "vdb", "vg": "vg0"}], "vgs": [{"vg": "vg0", "extent": 4 * 1024 ** 2, "free": GIB, "uuid": "u"}],
        "lvs": [{"vg": "vg0", "lv": "data", "size": volume * GIB, "uuid": "u", "dm": "/dev/dm-0"}],
        "mounts": ([{"dev": "/dev/dm-0", "source": "/dev/mapper/vg0-data", "target": "/srv/data", "fstype": "xfs",
                     "options": "rw", "size": int(filesystem * GIB * 0.99), "used": 0}] if mounted else [])
        if mounts else None,
        "fstab": [{"dev": "/dev/dm-0", "source": "/dev/vg0/data", "target": "/srv/data", "fstype": "xfs",
                   "options": "defaults", "size": 0, "used": 0}] if listed else [],
        "swaps": [], "fstab_swaps": [],
    }


def node(drawing, ident):
    return next(n for n in drawing["nodes"] if n["id"] == ident)


def test_the_layers_are_connected_and_agree():
    drawing = visual.lvm(storage())
    assert [n["id"] for n in drawing["nodes"]] == ["disk:vdb", "pv:vdb", "vg:vg0", "lv:vg0/data", "fs:vg0/data"]
    assert len(drawing["edges"]) == 4 and not drawing["warnings"]
    assert node(drawing, "fs:vg0/data")["status"] == "ok"


def test_a_file_system_smaller_than_its_volume_is_shown_as_a_gap():
    drawing = visual.lvm(storage(filesystem=2, volume=4))
    fs = node(drawing, "fs:vg0/data")
    assert fs["status"] == "bad" and fs["gap"] > 0 and fs["fill"] < fs["gap"] * 1.1
    assert "smaller than its logical volume" in drawing["warnings"][0]


def test_mounted_by_hand_and_unknown_are_not_the_same():
    assert node(visual.lvm(storage(listed=False)), "fs:vg0/data")["lines"][1] == "not in fstab"
    assert node(visual.lvm(storage(mounted=False)), "fs:vg0/data")["lines"][1] == "not mounted"
    assert node(visual.lvm(storage(mounts=False)), "fs:vg0/data")["lines"][1] == "mount state unknown"


def test_nothing_is_drawn_when_the_machine_did_not_answer():
    assert visual.lvm(dict(storage(), lvs=None)) is None


def test_before_and_after_names_what_changed():
    rows = visual.changes(visual.lvm(storage(2, 2)), visual.lvm(storage(4, 4)))
    changed = {r["what"]: r["details"] for r in rows}
    assert "2.00 GiB → 4.00 GiB" in changed["LV data"]


def test_the_machines_own_answer_is_shown_beside_the_prediction():
    key = "ann r /srv/f "  # as labd.collector.access_key writes it; importing that module runs it
    facts = {"paths": {"/srv/f": obj("/srv/f", 0o644, kind="file")}, "users": {"ann": {"exists": True, "groups": []}},
             "access": {key: True}}
    params = {"path": "/srv/f", "user": "ann", "op": "r"}
    assert visual_panel._permissions(facts, params)["actual"] is True
    assert visual_panel._permissions(facts, {**params, "mode": "0600"})["actual"] is None  # a hypothetical
