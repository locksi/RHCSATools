"""What grading looks for. Server-side only: none of this is sent to the browser before grading.

Each requirement names what it needs from the guest (`needs`, merged into the probe)
and judges the facts that come back. A test returns (True|False|None, observed);
None means it cannot be verified from this evidence. Missing evidence raises
KeyError and is reported as an error, never as the learner's mistake.

Requirements judge the resulting state, so any route to that state is accepted.
A weight of 0 marks a guard: it earns nothing, because an untouched machine already
satisfies it, but breaking it still fails a mandatory or critical requirement.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass, field, replace

GIB = 1024**3
MIB = 1024**2
CURRENT, REBOOT = "current", "reboot"


class Unknown(Exception):
    """The guest's own tools did not answer, so there is nothing to judge."""


@dataclass(frozen=True)
class Check:
    key: str
    requirement: str
    expected: str
    area: str  # what to review
    concept: str  # the Mistake Journal category
    explanation: str  # the mechanism, never the solution
    skills: tuple[str, ...]
    test: Callable = field(repr=False, default=None, compare=False)  # (facts, baseline) -> (ok, observed)
    needs: dict = field(default_factory=dict)
    weight: int = 2
    mandatory: bool = True
    critical: bool = False
    stage: str = CURRENT
    follows: tuple[str, ...] = ()  # a failure of one of these already explains a failure of this


def probe_for(checks) -> dict:
    """Merge what the requirements need into one request to the guest."""
    probe: dict = {}
    for check in checks:
        for key, value in check.needs.items():
            if key in ("queries", "scripts"):
                found = probe.setdefault(key, [])
                found.extend(v for v in value if v not in found)
            elif key in ("storage", "defaults"):
                probe[key] = True
                continue
            items = probe.setdefault(key, [])
            items += [item for item in value if item not in items]
    return probe


def _known(value):
    if value is None:
        raise Unknown
    return value


def _path(facts, path):
    return facts["paths"][path]


def _missing(entry, path):
    return (False, f"{path} does not exist") if not entry["exists"] else None


def octal(mode):
    return f"{mode:04o}"


# --- files and permissions ---------------------------------------------------


def is_type(path, kind, **meta):
    noun = {"dir": "a directory", "file": "a regular file"}[kind]

    def test(facts, _):
        entry = _path(facts, path)
        return _missing(entry, path) or (
            entry["type"] == kind,
            f"{path} is "
            + {"dir": "a directory", "file": "a regular file", "symlink": "a symbolic link"}.get(
                entry["type"], "something else"
            ),
        )

    return Check(
        key=f"type:{path}",
        requirement=f"{path} exists and is {noun}",
        expected=noun,
        test=test,
        needs={"paths": [path]},
        concept="object type",
        explanation="Check what the object is as well as that the name exists.",
        **meta,
    )


def owned(path, owner=None, group=None, **meta):
    wanted = ", ".join(x for x in (f"user {owner}" if owner else "", f"group {group}" if group else "") if x)

    def test(facts, _):
        entry = _path(facts, path)
        return _missing(entry, path) or (
            (owner is None or entry["owner"] == owner) and (group is None or entry["group"] == group),
            f"owned by {entry['owner']}:{entry['group']}",
        )

    return Check(
        key=f"owner:{path}",
        requirement=f"{path} belongs to {wanted}",
        expected=wanted,
        test=test,
        needs={"paths": [path]},
        concept="ownership",
        explanation="Ownership decides which of the three permission classes applies to each user.",
        **meta,
    )


def mode_is(path, mode, **meta):
    def test(facts, _):
        entry = _path(facts, path)
        return _missing(entry, path) or (entry["mode"] == mode, f"mode {octal(entry['mode'])}")

    return Check(
        key=f"mode:{path}",
        requirement=f"{path} has mode {octal(mode)}",
        expected=f"mode {octal(mode)}",
        test=test,
        needs={"paths": [path]},
        concept="mode bits",
        explanation="All twelve bits count, including SetUID, SetGID and sticky in the leading digit.",
        **meta,
    )


def no_other(paths, **meta):
    def test(facts, _):
        seen = []
        for path in paths:
            entry = _path(facts, path)
            if not entry["exists"]:
                return False, f"{path} does not exist"
            seen.append((path, entry["mode"]))
        bad = [f"{p} has mode {octal(m)}" for p, m in seen if m & 0o007]
        return not bad, "; ".join(bad) or "no permissions for other"

    return Check(
        key="no-other",
        requirement="'Other' has no permissions",
        expected="nothing for other",
        test=test,
        needs={"paths": list(paths)},
        concept="permission classes",
        explanation="Access for particular people should come through a user or group class.",
        weight=0,
        **meta,
    )


def no_acl(paths, **meta):
    def test(facts, _):
        found = []
        for path in paths:
            entry = _path(facts, path)
            if entry["exists"] and (entry["acl"] or entry["default_acl"]):
                found.append(path)
        return not found, f"extra ACL entries on {', '.join(found)}" if found else "no ACL entries"

    return Check(
        key="no-acl",
        requirement="No ACLs are used",
        expected="only owner, group and other",
        test=test,
        needs={"paths": list(paths)},
        concept="access control lists",
        explanation="This task asks for a solution with ownership and mode bits alone.",
        weight=0,
        **meta,
    )


def can(user, op, path, yes=True, without="", **meta):
    """Effective access as the kernel decides it, including every parent directory."""
    words = {"r": "read", "w": "change", "x": "enter"}
    key = " ".join((user, op, path, without))
    needs = {"access": [{"user": user, "op": op, "path": path, **({"without": without} if without else {})}]}

    def test(facts, _):
        result = facts["access"][key]
        if result is None:
            return False, f"the account {user} could not be tested"
        return result is yes, f"{user} {'can' if result else 'cannot'} {words[op]} {path}"

    verb = f"{'can' if yes else 'cannot'} {words[op]} {path}"
    meta.setdefault("weight", 2 if yes else 0)
    return Check(
        key=f"access:{key}",
        requirement=f"{user} {verb}",
        expected=f"{user} {verb}",
        test=test,
        needs=needs,
        concept="effective access",
        explanation="Access needs search permission on every directory of the path, then the bits of "
        "exactly one class on the object itself.",
        **meta,
    )


def through_group(user, path, group, **meta):
    normal = " ".join((user, "r", path, ""))
    removed = " ".join((user, "r", path, group))

    def test(facts, _):
        now, without = facts["access"][normal], facts["access"][removed]
        if now is None or without is None:
            return False, f"{user} or the group {group} could not be tested"
        if not now:
            return False, f"{user} cannot read {path}"
        return (
            not without,
            f"{user} could still read it without {group}" if without else f"{user} reads it as a member of {group}",
        )

    return Check(
        key=f"via:{user}:{path}",
        requirement=f"{user}'s access comes from the group {group}",
        expected=f"membership of {group} is what grants it",
        test=test,
        needs={
            "access": [
                {"user": user, "op": "r", "path": path},
                {"user": user, "op": "r", "path": path, "without": group},
            ]
        },
        concept="group based access",
        explanation="Granting through a group means the next team member needs only the membership.",
        **meta,
    )


def memberships(user, groups, exact=True, **meta):
    """`groups`: the supplementary and primary groups the account should still have."""
    wanted = sorted(set(groups))

    def test(facts, _):
        entry = facts["users"][user]
        if not entry["exists"]:
            return False, f"the account {user} no longer exists"
        have = set(entry["groups"])
        ok = have == set(wanted) if exact else set(wanted) <= have
        return ok, f"{user} is in: {', '.join(sorted(have))}"

    requirement = f"{user}'s group memberships are unchanged" if exact else f"{user} keeps every group they had"
    meta.setdefault("weight", 0)
    return Check(
        key=f"groups:{user}",
        requirement=requirement,
        expected=", ".join(wanted),
        test=test,
        needs={"users": [user]},
        concept="group membership",
        explanation="usermod -G replaces the supplementary group list; appending needs -a as well.",
        **meta,
    )


def contents(path, sha256, volume=None, **meta):
    """volume is (mount, group, name) for a file that lives on its own file system: it can only be read
    while that volume is the one mounted there. A volume that no longer exists has lost the data."""

    def test(facts, _):
        if volume:
            mount, group, name = volume
            found = _lv(facts, group, name)
            if found is None:
                return False, f"the volume {group}/{name} no longer exists"
            live = facts["mounts"][mount]
            if not live["mounted"] or live["device"] != found["dm"]:
                return None, f"cannot look: {group}/{name} is not what is mounted on {mount}"
        entry = _path(facts, path)
        if not entry["exists"] or entry["type"] != "file":
            return False, f"{path} is gone"
        found = entry.get("sha256")
        return found == sha256, "contents unchanged" if found == sha256 else "contents changed"

    meta.setdefault("weight", 0)
    meta.setdefault("critical", True)
    needs = {"paths": [path], **({"mounts": [volume[0]], **STORE} if volume else {})}
    return Check(
        key=f"data:{path}",
        requirement=f"The data in {path} is preserved",
        expected="unchanged contents",
        test=test,
        needs=needs,
        concept="data preservation",
        explanation="Administration tasks should leave existing data intact.",
        **meta,
    )


# The drop box is exercised on a disposable copy of the directory, in its own mount namespace.
def dropbox(directory, first, second, behaviour, group, **meta):
    needs = {"sandbox": [{"dir": directory, "first": first, "second": second}]}
    texts = {
        "create": (
            f"Members can create files in {directory}",
            "both members can create a file",
            "Creating a name needs write and search permission on the directory.",
        ),
        "inherit": (
            f"New files in {directory} belong to {group}",
            f"group {group}",
            "A directory's SetGID bit passes its group to what is created inside.",
        ),
        "protect": (
            f"A member cannot delete or rename another member's file in {directory}",
            "delete and rename are refused",
            "Deleting and renaming are changes to the directory, not the file. The sticky bit limits them.",
        ),
        "edit": (
            f"A member can change a new file that another member created in {directory}",
            "group members can write to each other's new files",
            "New files take their permissions from the creator's umask unless the directory has a default ACL.",
        ),
    }

    def test(facts, _):
        seen = facts["sandbox"][directory]
        if not seen["ran"]:
            if seen["why"] == "not a directory":
                return False, f"{directory} is not a directory"
            raise Unknown
        if behaviour == "create":
            ok = seen["created"] and seen["second_created"]
            return ok, "both members created a file" if ok else "a member could not create a file"
        if not seen["created"]:
            return False, "no member could create a file to test with"
        if behaviour == "inherit":
            return seen["group"] == group, f"the new file belonged to group {seen['group']}"
        if behaviour == "edit":
            return seen["other_writable"], (
                "another member can change it" if seen["other_writable"] else "another member cannot change it"
            )
        ok = not seen["other_deleted"] and not seen["other_renamed"]
        return ok, "refused" if ok else "another member could remove or rename it"

    requirement, expected, explanation = texts[behaviour]
    return Check(
        key=f"dropbox:{behaviour}",
        requirement=requirement,
        expected=expected,
        test=test,
        needs=needs,
        concept={
            "create": "directory permissions",
            "inherit": "SetGID on directories",
            "protect": "sticky bit",
            "edit": "default permissions",
        }[behaviour],
        explanation=explanation,
        **meta,
    )


# --- storage -----------------------------------------------------------------


def _storage(facts, key):
    return _known(facts["storage"][key])


def _lv(facts, group, volume):
    return next((v for v in _storage(facts, "lvs") if v["vg"] == group and v["lv"] == volume), None)


def _disk(facts, serial):
    return next((d for d in _storage(facts, "disks") if d["type"] == "disk" and d["serial"] == serial), None)


def _group_devices(facts, group):
    return sorted(p["pv"] for p in _storage(facts, "pvs") if p["vg"] == group)


def _on_disk(facts, device, disk):
    """Is this kernel device the disk itself or one of its partitions?"""
    return device == disk["name"] or any(
        d["name"] == device and d["parent"] == disk["name"] for d in _storage(facts, "disks")
    )


def _gib(size):
    return f"{size / GIB:.2f} GiB"


STORE = {"storage": True}


def lv_size(group, volume, mib, **meta):
    """The size asked for, allowing one extent of rounding upwards."""

    def test(facts, _):
        found = _lv(facts, group, volume)
        if found is None:
            return False, f"there is no logical volume {group}/{volume}"
        extent = next((g["extent"] for g in _storage(facts, "vgs") if g["vg"] == group), 4 * MIB)
        return mib * MIB <= found["size"] < mib * MIB + max(extent, 4 * MIB), _gib(found["size"])

    return Check(
        key="lv-size",
        requirement=f"Logical volume {group}/{volume} is {_gib(mib * MIB)}",
        expected=_gib(mib * MIB),
        test=test,
        needs=STORE,
        concept="logical volume size",
        explanation="lvcreate and lvextend work in whole extents; + adds to the current size, without "
        "it the figure is the new total.",
        **meta,
    )


def lv_extents(group, volume, count, **meta):
    def test(facts, _):
        found = _lv(facts, group, volume)
        if found is None:
            return False, f"there is no logical volume {group}/{volume}"
        extent = next((g["extent"] for g in _storage(facts, "vgs") if g["vg"] == group), 0)
        if not extent:
            raise Unknown
        return found["size"] == count * extent, f"{found['size'] // extent} extents of {extent // MIB} MiB"

    return Check(
        key="lv-extents",
        requirement=f"Logical volume {group}/{volume} is exactly {count} extents",
        expected=f"{count} extents",
        test=test,
        needs=STORE,
        concept="logical volume size",
        explanation="lvcreate -l counts extents; -L takes a size.",
        **meta,
    )


def lv_absent(group, volume, **meta):
    def test(facts, _):
        if not any(g["vg"] == group for g in _storage(facts, "vgs")):
            return False, f"the volume group {group} is gone"
        found = _lv(facts, group, volume)
        return found is None, "removed" if found is None else "it still exists"

    return Check(
        key=f"lv-absent:{volume}",
        requirement=f"Logical volume {group}/{volume} no longer exists",
        expected="removed",
        test=test,
        needs=STORE,
        concept="removing volumes",
        explanation="Removal works from the top down: unmount, take it out of fstab, then lvremove.",
        **meta,
    )


def unused_mount(mount, **meta):
    def test(facts, _):
        entry = facts["mounts"][mount]
        left = [
            w
            for w, present in (("still mounted", entry["mounted"]), ("still in /etc/fstab", entry["fstab"]))
            if present
        ]
        return not left, ", ".join(left) or "not mounted and not in fstab"

    return Check(
        key=f"unused:{mount}",
        requirement=f"{mount} is neither mounted nor listed in /etc/fstab",
        expected="no mount and no fstab line",
        test=test,
        needs={"mounts": [mount]},
        concept="persistent mounts",
        explanation="A line in fstab for a volume that no longer exists stops the next boot.",
        **meta,
    )


def disk_released(serial, size_gib, **meta):
    def test(facts, _):
        disk = _disk(facts, serial)
        if disk is None:
            raise Unknown
        held = [p["pv"] for p in _storage(facts, "pvs") if _on_disk(facts, p["pv"], disk)]
        if held:
            return False, f"still a physical volume: {', '.join(held)}"
        return disk["fstype"] != "LVM2_member", "no longer used by LVM"

    return Check(
        key="disk-released",
        requirement=f"The {size_gib} GiB disk is no longer used by LVM",
        expected="not a physical volume",
        test=test,
        needs=STORE,
        concept="physical volumes",
        explanation="pvmove empties a physical volume, vgreduce takes it out of the group, pvremove erases its label.",
        **meta,
    )


def swap_active(group, volume, key="swap-on", stage=CURRENT, **meta):
    def test(facts, _):
        found = _lv(facts, group, volume)
        if found is None:
            return False, f"there is no logical volume {group}/{volume}"
        on = any(s["dev"] == found["dm"] for s in _storage(facts, "swaps"))
        return on, "in use as swap" if on else "not in use as swap"

    after = " again after a reboot" if stage == REBOOT else ""
    return Check(
        key=key,
        requirement=f"{group}/{volume} is active as swap space{after}",
        expected=f"active swap{after}",
        test=test,
        needs=STORE,
        stage=stage,
        concept="persistent swap" if stage == REBOOT else "swap space",
        explanation="mkswap writes the signature, swapon uses it now, and /etc/fstab uses it at boot.",
        **meta,
    )


def swap_in_fstab(group, volume, **meta):
    def test(facts, _):
        found = _lv(facts, group, volume)
        if found is None:
            return False, f"there is no logical volume {group}/{volume}"
        listed = any(s["dev"] == found["dm"] for s in _storage(facts, "fstab_swaps"))
        return listed, "listed in /etc/fstab" if listed else "not listed in /etc/fstab"

    return Check(
        key="swap-fstab",
        requirement=f"/etc/fstab activates {group}/{volume} as swap",
        expected="a swap line in fstab",
        test=test,
        needs=STORE,
        concept="persistent swap",
        explanation="Swap turned on by hand is off again after a reboot.",
        **meta,
    )


def _swap_part(facts, serial, mib, source):
    disk = _disk(facts, serial)
    if disk is None:
        raise Unknown
    parts = {d["name"]: d for d in _storage(facts, "disks") if d["type"] == "part" and d["parent"] == disk["name"]}
    for entry in _storage(facts, source):
        found = parts.get(entry["dev"].rsplit("/", 1)[-1])
        if found and abs(found["size"] - mib * MIB) <= 16 * MIB:
            return True
    return False


def swap_partition(serial, mib, key="swap-on", stage=CURRENT, **meta):
    def test(facts, _):
        on = _swap_part(facts, serial, mib, "swaps")
        return on, "in use as swap" if on else "no partition of that size and disk is in use as swap"

    after = " again after a reboot" if stage == REBOOT else ""
    return Check(
        key=key,
        requirement=f"A {mib} MiB partition of the chosen disk is active swap{after}",
        expected=f"active swap partition{after}",
        test=test,
        needs=STORE,
        stage=stage,
        concept="persistent swap" if stage == REBOOT else "swap space",
        explanation="mkswap writes the signature, swapon uses it now, and /etc/fstab uses it at boot.",
        **meta,
    )


def swap_partition_fstab(serial, mib, **meta):
    def test(facts, _):
        listed = _swap_part(facts, serial, mib, "fstab_swaps")
        return listed, "listed in /etc/fstab" if listed else "not listed in /etc/fstab"

    return Check(
        key="swap-fstab",
        requirement="/etc/fstab activates the swap partition",
        test=test,
        expected="a swap line in fstab",
        needs=STORE,
        concept="persistent swap",
        explanation="Swap turned on by hand is off again after a reboot.",
        **meta,
    )


def same_volumes(group, volumes, **meta):
    """The group and volumes are the ones that were there at the start."""

    def ids(facts):
        vg = next((g["uuid"] for g in _storage(facts, "vgs") if g["vg"] == group), None)
        return [vg] + [(_lv(facts, group, v) or {}).get("uuid") for v in volumes]

    def test(facts, baseline):
        try:
            was = ids(baseline)
        except (KeyError, TypeError, Unknown):
            return None, "the starting state was not recorded"
        if None in was:
            return None, "the starting state was not recorded"
        same = ids(facts) == was
        return same, "the original group and volumes" if same else "a group or volume was removed or recreated"

    return Check(
        key="same-volumes",
        requirement="The volume group and its volumes were not recreated",
        expected="the same identifiers as at the start",
        test=test,
        needs=STORE,
        concept="data preservation",
        weight=0,
        critical=True,
        explanation="Recreating a volume discards what it held.",
        **meta,
    )


def extent_size(group, mib, **meta):
    def test(facts, _):
        found = next((g for g in _storage(facts, "vgs") if g["vg"] == group), None)
        if found is None:
            return False, f"there is no volume group {group}"
        return found["extent"] == mib * MIB, f"{found['extent'] / MIB:g} MiB"

    return Check(
        key="extent",
        requirement=f"{group} uses {mib} MiB extents",
        expected=f"{mib} MiB",
        test=test,
        needs=STORE,
        concept="extent size",
        explanation="The extent size is chosen when the volume group is created.",
        **meta,
    )


def group_on(group, serial, size_gib, **meta):
    def test(facts, _):
        disk, devices = _disk(facts, serial), _group_devices(facts, group)
        if disk is None:
            raise Unknown
        if not devices:
            return False, f"there is no volume group {group}"
        ok = all(_on_disk(facts, device, disk) for device in devices)
        return ok, f"physical volumes: {', '.join(devices)}"

    return Check(
        key="group-disk",
        requirement=f"Volume group {group} is built only on the {size_gib} GiB disk",
        expected=f"only the {size_gib} GiB disk",
        test=test,
        needs=STORE,
        concept="physical volumes",
        explanation="Identify a disk by size and serial before writing to it; names can differ.",
        **meta,
    )


def pv_is_partition(group, serial, size_mib, **meta):
    def test(facts, _):
        disk, devices = _disk(facts, serial), _group_devices(facts, group)
        if disk is None:
            raise Unknown
        parts = [
            d
            for d in _storage(facts, "disks")
            if d["type"] == "part" and d["parent"] == disk["name"] and d["name"] in devices
        ]
        if not parts:
            return False, f"no partition of that disk is a physical volume of {group}"
        ok = disk["pttype"] == "gpt" and len(parts) == 1 and abs(parts[0]["size"] - size_mib * MIB) <= 16 * MIB
        return ok, f"{disk['pttype'] or 'no'} table, partition of {_gib(parts[0]['size'])}"

    return Check(
        key="partition",
        requirement=f"The physical volume is a GPT partition of {_gib(size_mib * MIB)}",
        expected=f"GPT, {_gib(size_mib * MIB)}",
        test=test,
        needs=STORE,
        concept="GPT partitioning",
        explanation="A partition table divides a disk; LVM then uses a partition like a small disk. "
        "GB and GiB are different units.",
        **meta,
    )


def disk_untouched(serial, size_gib, **meta):
    def test(facts, _):
        disk = _disk(facts, serial)
        if disk is None:
            raise Unknown
        used = []
        if disk["fstype"] or disk["pttype"]:
            used.append(disk["fstype"] or f"{disk['pttype']} partition table")
        if any(d["parent"] == disk["name"] for d in _storage(facts, "disks")):
            used.append("in use")
        return not used, f"it now holds: {', '.join(used)}" if used else "untouched"

    meta.setdefault("weight", 0)
    meta.setdefault("critical", True)
    return Check(
        key="reserved-disk",
        requirement=f"The reserved {size_gib} GiB disk is untouched",
        expected="no signature or partition",
        test=test,
        needs=STORE,
        concept="choosing the right device",
        explanation="Writing to the wrong device destroys data. Look before every write.",
        **meta,
    )


def only_disks(group, serials, **meta):
    def test(facts, _):
        disks = [_disk(facts, s) for s in serials]
        if None in disks:
            raise Unknown
        devices = _group_devices(facts, group)
        ok = bool(devices) and all(any(_on_disk(facts, d, disk) for disk in disks) for d in devices)
        return ok, f"physical volumes: {', '.join(devices) or 'none'}"

    meta.setdefault("weight", 0)
    return Check(
        key="no-new-disks",
        requirement=f"No disks were added to {group}",
        expected="same disks",
        test=test,
        needs=STORE,
        concept="exercise constraints",
        explanation="Use the free space the group already has.",
        **meta,
    )


def mounted(mount, fs, group, volume, key="mounted", stage=CURRENT, **meta):
    if stage == REBOOT:  # if it was never set up, that is the one problem to report
        meta.setdefault("follows", ("mounted", f"mounted:{mount}", "fstab", f"fstab:{mount}"))

    def test(facts, _):
        entry, found = facts["mounts"][mount], _lv(facts, group, volume)
        if not entry["mounted"]:
            return False, f"nothing is mounted on {mount}"
        ok = (
            found is not None
            and entry["device"] == found["dm"]
            and entry["fstype"] == fs
            and "ro" not in entry["options"].split(",")
        )
        return ok, f"{entry['fstype']} from {entry['source']}" + (
            ", read-only" if "ro" in entry["options"].split(",") else ""
        )

    after = " again after a reboot" if stage == REBOOT else ""
    return Check(
        key=key,
        requirement=f"{group}/{volume} is mounted on {mount} as {fs}{after}",
        expected=f"{fs} on {mount}, read-write{after}",
        test=test,
        needs={"mounts": [mount], **STORE},
        stage=stage,
        concept="persistent mounts" if stage == REBOOT else "file system mounting",
        explanation="A mount made by hand lasts until reboot. /etc/fstab is what mounts it at boot."
        if stage == REBOOT
        else "A file system must be created on the volume and then mounted.",
        **meta,
    )


def in_fstab(mount, key="fstab", **meta):
    def test(facts, _):
        entry = facts["mounts"][mount]
        return entry["fstab"], "an fstab entry exists" if entry["fstab"] else "no fstab entry"

    return Check(
        key=key,
        requirement=f"/etc/fstab has an entry for {mount}",
        expected="an fstab entry",
        test=test,
        needs={"mounts": [mount]},
        concept="persistent mounts",
        explanation="Without an entry nothing mounts the file system at the next boot.",
        **meta,
    )


def fstab_options(mount, wanted=(), unwanted=(), **meta):
    """Options written in /etc/fstab. Other options beside them are fine."""

    def test(facts, _):
        entry = facts["mounts"][mount]
        if not entry["fstab"]:
            return False, "no fstab entry"
        have = set(entry["fstab_options"].split(","))
        ok = set(wanted) <= have and not have & set(unwanted)
        return ok, f"fstab options: {entry['fstab_options']}"

    parts = ([f"includes {', '.join(wanted)}"] if wanted else []) + (
        [f"does not include {', '.join(unwanted)}"] if unwanted else []
    )
    return Check(
        key="fstab-options",
        requirement=f"The fstab options for {mount} {' and '.join(parts)}",
        expected=" and ".join(parts),
        test=test,
        needs={"mounts": [mount]},
        concept="mount options",
        explanation="The fourth fstab field controls how the file system is mounted at boot.",
        follows=("fstab",),
        **meta,
    )


def live_options(mount, wanted, **meta):
    def test(facts, _):
        entry = facts["mounts"][mount]
        if not entry["mounted"]:
            return False, f"nothing is mounted on {mount}"
        return set(wanted) <= set(entry["options"].split(",")), f"mounted with {entry['options']}"

    return Check(
        key="live-options",
        requirement=f"{mount} is currently mounted with {', '.join(wanted)}",
        expected=", ".join(wanted),
        test=test,
        needs={"mounts": [mount]},
        concept="mount options",
        explanation="Changing fstab does not change a file system that is already mounted; remount it.",
        follows=("mounted",),
        **meta,
    )


def fstab_by_uuid(mount, **meta):
    def test(facts, _):
        entry = facts["mounts"][mount]
        if not entry["fstab"]:
            return False, "no fstab entry"
        source = entry["fstab_source"]
        return source.startswith(("UUID=", "/dev/disk/by-uuid/")), f"fstab names {source}"

    return Check(
        key="fstab-uuid",
        requirement=f"The fstab entry for {mount} identifies the file system by UUID",
        expected="UUID=...",
        test=test,
        needs={"mounts": [mount]},
        concept="persistent mounts",
        explanation="A UUID belongs to the file system and does not change when device names do.",
        follows=("fstab",),
        **meta,
    )


def fs_fills(mount, group, volume, min_mib=0, **meta):
    """The file system must have grown with its volume, to the size asked for if one was.
    Its own metadata takes a little."""

    def test(facts, _):
        entry, found = facts["mounts"][mount], _lv(facts, group, volume)
        if found is None:
            return False, f"there is no logical volume {group}/{volume}"
        if not entry["mounted"] or entry["device"] != found["dm"]:
            return False, f"{group}/{volume} is not mounted on {mount}"
        return (
            entry["size"] >= max(found["size"], min_mib * MIB) * 0.9,
            f"the volume is {_gib(found['size'])}, the file system {_gib(entry['size'])}",
        )

    meta.setdefault("follows", ("mounted", f"mounted:{mount}"))
    wanted = f"is {_gib(min_mib * MIB)}, the whole volume" if min_mib else "uses the whole volume"
    return Check(
        key="fs-size",
        requirement=f"The file system on {mount} {wanted}",
        expected="file system as large as the volume, less overhead",
        test=test,
        needs={"mounts": [mount], **STORE},
        concept="file system growth",
        explanation="Enlarging a logical volume does not tell the file system, which records its own size.",
        **meta,
    )


def not_shrunk(group, volume, mib, **meta):
    def test(facts, _):
        found = _lv(facts, group, volume)
        if found is None:
            return False, f"there is no logical volume {group}/{volume}"
        return found["size"] >= mib * MIB, _gib(found["size"])

    meta.setdefault("weight", 0)
    return Check(
        key="lv-kept",
        requirement=f"{group}/{volume} keeps its size",
        expected=_gib(mib * MIB),
        test=test,
        needs=STORE,
        concept="exercise constraints",
        explanation="The fix is above the volume, not in it.",
        **meta,
    )


def not_recreated(mount, group, volume, **meta):
    """Compare identities with those recorded when the exercise was prepared."""

    def test(facts, baseline):
        now = (
            _lv(facts, group, volume),
            facts["mounts"][mount].get("uuid"),
            next((g for g in _storage(facts, "vgs") if g["vg"] == group), None),
        )
        try:
            was = (
                _lv(baseline, group, volume),
                baseline["mounts"][mount]["uuid"],
                next(g for g in _storage(baseline, "vgs") if g["vg"] == group),
            )
        except (KeyError, TypeError, StopIteration, Unknown):
            return None, "the starting state was not recorded"
        if was[0] is None:
            return None, "the starting state was not recorded"
        if now[0] is None or now[2] is None:
            return False, "the volume or its group is gone"
        changed = [
            name
            for name, a, b in (
                ("volume group", was[2]["uuid"], now[2]["uuid"]),
                ("logical volume", was[0]["uuid"], now[0]["uuid"]),
            )
            if a != b
        ]
        if now[1] is not None and was[1] != now[1]:
            changed.append("file system")
        return not changed, f"recreated: {', '.join(changed)}" if changed else "same volume and file system"

    return Check(
        key="same-volume",
        requirement="The volume group, volume and file system were not recreated",
        expected="the same identifiers as at the start",
        test=test,
        needs={"mounts": [mount], **STORE},
        concept="data preservation",
        weight=0,
        critical=True,
        explanation="Recreating a volume or file system discards what it held.",
        **meta,
    )


def unverifiable(key, requirement, why, **meta):
    """A rule about what happened on the way, which the final state cannot show."""
    return Check(
        key=key,
        requirement=requirement,
        expected="(a rule about how you work)",
        test=lambda facts, baseline: (None, why),
        concept="exercise constraints",
        weight=0,
        mandatory=False,
        explanation="This is stated as a rule of the task but is not graded.",
        **meta,
    )


# --- file contents, links and archives ---------------------------------------


def text_is(path, lines, ordered=True, **meta):
    """The file holds exactly these lines. Blank lines and trailing spaces do not matter."""

    def test(facts, _):
        found = facts["texts"][path]
        if not found["exists"]:
            return False, f"{path} is not there as a regular file"
        have = [line.rstrip() for line in found["lines"] if line.strip()]
        want = list(lines)
        if not ordered:
            have, want = sorted(have), sorted(want)
        if found["whole"] and have == want:
            return True, f"{len(have)} line(s) as expected"
        missing = len([w for w in want if w not in have])
        return (
            False,
            f"{len(have)} line(s), {missing} expected line(s) missing, {len(set(have) - set(want))} unexpected",
        )

    name = path.rsplit("/", 1)[1]
    meta.setdefault("key", f"text:{name}")
    meta.setdefault("concept", "output redirection and filtering")
    meta.setdefault("explanation", "Compare what the file holds with what was asked for, line by line.")
    return Check(
        requirement=f"{path} has exactly the requested content",
        expected=f"{len(lines)} line(s)" + (" in order" if ordered else ""),
        test=test,
        needs={"texts": [path]},
        **meta,
    )


def text_contains(path, wanted, label, **meta):
    def test(facts, _):
        found = facts["texts"][path]
        if not found["exists"]:
            return False, f"{path} is not there as a regular file"
        present = any(wanted in line for line in found["lines"])
        return present, "found" if present else "not found"

    meta.setdefault("key", f"has:{path.rsplit('/', 1)[1]}")
    meta.setdefault("concept", "file editing")
    meta.setdefault("explanation", "The line must be present exactly as requested.")
    return Check(requirement=f"{path} contains {label}", expected=label, test=test, needs={"texts": [path]}, **meta)


def absent(path, **meta):
    def test(facts, _):
        return not facts["paths"][path]["exists"], "removed" if not facts["paths"][path]["exists"] else "still there"

    meta.setdefault("key", f"absent:{path.rsplit('/', 1)[1]}")
    meta.setdefault("concept", "file operations")
    meta.setdefault("explanation", "Moving or removing changes which names exist.")
    return Check(
        requirement=f"{path} is no longer there", expected="absent", test=test, needs={"paths": [path]}, **meta
    )


def symlink(path, target, resolves, **meta):
    """`target` lists the link texts that are acceptable."""

    def test(facts, _):
        entry = facts["paths"][path]
        if not entry["exists"] or entry["type"] != "symlink":
            return False, "there is no symbolic link there"
        return entry["target"] in target, f"points to {entry['target']}"

    meta.setdefault("key", f"link:{path.rsplit('/', 1)[1]}")
    meta.setdefault("concept", "symbolic links")
    meta.setdefault(
        "explanation", "A symbolic link stores a path; a relative one is resolved from the link's own directory."
    )
    return Check(
        requirement=f"{path} is a symbolic link to {resolves}",
        expected=" or ".join(target),
        test=test,
        needs={"paths": [path]},
        **meta,
    )


def same_file(first, second, **meta):
    def test(facts, _):
        a, b = facts["paths"][first], facts["paths"][second]
        if not a["exists"] or not b["exists"]:
            return False, "one of the two names is missing"
        if a["type"] != "file" or b["type"] != "file":
            return False, "both names must be the file itself, not a symbolic link"
        return a["inode"] == b["inode"], f"inodes {a['inode']} and {b['inode']}"

    meta.setdefault("key", f"hard:{second.rsplit('/', 1)[1]}")
    meta.setdefault("concept", "hard links")
    meta.setdefault("explanation", "Hard links are two names for one inode; the data lives as long as one name does.")
    return Check(
        requirement=f"{second} is a hard link to {first}",
        expected="one inode, two names",
        test=test,
        needs={"paths": [first, second]},
        **meta,
    )


def archive_holds(path, members, compression, **meta):
    """Member names are compared without a leading ./ or slash, and directory entries are ignored."""

    def test(facts, _):
        found = facts["archives"][path]
        if not found["exists"]:
            return False, f"{path} does not exist"
        if not found["ok"]:
            return False, "tar cannot read it"
        if found["compression"] != compression:
            return False, f"compressed with {found['compression']}"
        have = {m.removeprefix("./").lstrip("/") for m in found["members"] if not m.endswith("/")}
        want = set(members)
        tails = {w: any(h == w or h.endswith("/" + w) for h in have) for w in want}
        extra = [h for h in have if not any(h == w or h.endswith("/" + w) for w in want)]
        ok = all(tails.values()) and not extra
        return ok, f"{sum(tails.values())} of {len(want)} wanted files, {len(extra)} other(s)"

    meta.setdefault("key", f"archive:{path.rsplit('/', 1)[1]}")
    meta.setdefault("concept", "archives and compression")
    meta.setdefault("explanation", "The archive's member list and compression are what another person would receive.")
    return Check(
        requirement=f"{path} is a {compression}-compressed tar archive of exactly the requested files",
        expected=", ".join(sorted(members)),
        test=test,
        needs={"archives": [path]},
        **meta,
    )


# --- accounts ----------------------------------------------------------------


def _user(facts, name):
    return facts["users"][name]


def user_is(
    name,
    label,
    test_entry,
    expected,
    key="",
    concept="user accounts",
    explanation="The account database is what login and the tools read.",
    stage=CURRENT,
    **meta,
):
    """`test_entry(entry)` gives (ok, observed) for an account that exists."""

    def test(facts, _):
        entry = _user(facts, name)
        if not entry["exists"]:
            return False, f"there is no user {name}"
        return test_entry(entry)

    return Check(
        key=key or f"user:{name}:{label.split()[0]}",
        requirement=f"{name} {label}",
        expected=expected,
        test=test,
        needs={"users": [name]},
        concept=concept,
        explanation=explanation,
        stage=stage,
        **meta,
    )


def user_absent(name, **meta):
    def test(facts, _):
        return not _user(facts, name)["exists"], "gone" if not _user(facts, name)["exists"] else "still there"

    return Check(
        key=f"nouser:{name}",
        requirement=f"User {name} does not exist",
        expected="no such user",
        test=test,
        needs={"users": [name]},
        concept="user removal",
        explanation="userdel removes the account; -r also removes its home and mail.",
        **meta,
    )


def field_is(name, field, value, label, **meta):
    return user_is(
        name,
        label,
        lambda e: (e[field] == value, f"{field} is {e[field]}"),
        f"{field}={value}",
        key=f"{field}:{name}",
        **meta,
    )


def in_groups(name, groups, exact=False, **meta):
    wanted = set(groups) | ({name} if exact else set())

    def judge(entry):
        have = set(entry["groups"])
        ok = have == wanted if exact else wanted <= have
        return ok, f"groups {', '.join(sorted(have))}"

    return user_is(
        name,
        f"is a member of {', '.join(sorted(groups))}",
        judge,
        ", ".join(sorted(wanted)),
        key=f"groups:{name}",
        concept="group membership",
        explanation="usermod -G replaces supplementary groups; -aG adds to them.",
        **meta,
    )


def password_set(name, password, **meta):
    def test(facts, _):
        ok = facts["passwords"][name]
        if ok is None:
            raise Unknown
        return ok, "the password matches" if ok else "the password is not the requested one"

    return Check(
        key=f"password:{name}",
        requirement=f"{name} has the requested password",
        expected="it matches",
        test=test,
        needs={"passwords": [{"user": name, "password": password}]},
        concept="passwords",
        explanation="passwd sets a password; the hash is compared inside the machine.",
        **meta,
    )


def sudo_allows(name, command, yes=True, **meta):
    """`command` must (not) appear in what sudo says the user may run."""

    def test(facts, _):
        rules = facts["sudo"][name]
        if rules is None:
            return (not yes), "sudo grants nothing to this user"
        allowed = any(
            command == part.strip() or part.strip() == "ALL"
            for rule in rules
            for part in rule.split(")", 1)[-1].replace("NOPASSWD:", "").split(",")
        )
        return allowed == yes, "; ".join(rules) or "nothing"

    verb = "may" if yes else "may not"
    return Check(
        key=f"sudo:{name}:{command.split('/')[-1]}:{yes}",
        requirement=f"{name} {verb} run {command} with sudo",
        expected=f"{verb} run it",
        test=test,
        needs={"sudo": [name]},
        concept="sudo rules",
        explanation="sudo reads /etc/sudoers and the files in /etc/sudoers.d.",
        **meta,
    )


def umask_is(name, value, **meta):
    def test(facts, _):
        found = facts["umasks"][name]
        if found is None:
            raise Unknown
        return int(found, 8) == int(value, 8), f"umask {found}"

    return Check(
        key=f"umask:{name}",
        requirement=f"A login shell of {name} has umask {value}",
        expected=value,
        test=test,
        needs={"umasks": [name]},
        concept="default permissions",
        explanation="The umask takes bits away from new files; shell start-up files set it.",
        **meta,
    )


def default_is(setting, value, **meta):
    def test(facts, _):
        if facts["defaults"] is None:
            raise Unknown
        found = facts["defaults"].get(setting)
        return found == str(value), f"{setting} is {found}"

    return Check(
        key=f"default:{setting}",
        requirement=f"New accounts get {setting} {value}",
        expected=str(value),
        test=test,
        needs={"defaults": True},
        concept="account defaults",
        explanation="useradd reads /etc/login.defs when it creates an account.",
        **meta,
    )


# --- questions about the running system ---------------------------------------


def query(kind, arg, requirement, expected, judge, key="", concept="", explanation="", stage=CURRENT, **meta):
    """`judge(value)` gives True or False for the collector's answer."""
    name = f"{kind} {arg}".strip()

    def test(facts, _):
        value = facts["queries"][name]
        if value is None:
            raise Unknown
        shown = ", ".join(value) if isinstance(value, list) else value
        return judge(value), shown or "nothing"

    return Check(
        key=key or (f"{kind}:{arg}" if arg else kind),
        requirement=requirement,
        expected=expected,
        test=test,
        needs={"queries": [[kind, arg]]},
        concept=concept or kind,
        explanation=explanation,
        stage=stage,
        **meta,
    )


def unit_active(unit, yes=True, **meta):
    word = "active" if yes else "inactive"
    return query(
        "unit",
        unit,
        f"{unit} is {'running' if yes else 'not running'}",
        word,
        lambda v: ("ActiveState=active" in v) == yes,
        key=f"active:{unit}",
        concept="service state",
        explanation="systemctl start and stop act now; they say nothing about boot.",
        **meta,
    )


def unit_enabled(unit, state="enabled", **meta):
    return query(
        "unit",
        unit,
        f"{unit} is {state}",
        state,
        lambda v: f"UnitFileState={state}" in v,
        key=f"{state}:{unit}",
        concept="service boot state",
        explanation="enable, disable and mask decide what happens at boot.",
        **meta,
    )


def script_does(path, args, lines, rc=0, key="", stage=CURRENT, **meta):
    """Running the script with these arguments prints these lines and exits with this status."""
    item = {"path": path, "args": list(args)}
    name = json.dumps([path, *args])
    shown = " ".join([path.rsplit("/", 1)[-1], *(f"'{a}'" if " " in a or not a else a for a in args)])

    def test(facts, _):
        found = facts["scripts"][name]
        if not found["exists"]:
            return False, "there is no such file"
        if not found["executable"]:
            return False, "the file is not executable"
        if "rc" not in found:
            raise Unknown
        got = [line.rstrip() for line in found["out"].rstrip("\n").split("\n")] if found["out"].strip() else []
        return got == list(lines) and found["rc"] == rc, f"printed {got or 'nothing'}, exit status {found['rc']}"

    expected = f"{' / '.join(lines) or 'nothing'}, exit status {rc}"
    return Check(key=key or f"run:{shown}", requirement=f"{shown} gives the required result", expected=expected,
                 test=test, needs={"scripts": [item]}, stage=stage,
                 concept=meta.pop("concept", "shell scripts"),
                 explanation=meta.pop("explanation", "The script is run, not read: only what it does counts."), **meta)


def guard(check):
    """A condition that already holds at the start: breaking it fails the work, keeping it earns nothing."""
    return replace(check, weight=0)
