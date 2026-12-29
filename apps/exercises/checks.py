"""What grading looks for. Server-side only: none of this is sent to the browser before grading.

Each requirement names what it needs from the guest (`needs`, merged into the probe)
and judges the facts that come back. A test returns (True|False|None, observed);
None means it cannot be verified from this evidence. Missing evidence raises
KeyError and is reported as an error, never as the learner's mistake.

Requirements judge the resulting state, so any route to that state is accepted.
A weight of 0 marks a guard: it earns nothing, because an untouched machine already
satisfies it, but breaking it still fails a mandatory or critical requirement.
"""
from collections.abc import Callable
from dataclasses import dataclass, field

GIB = 1024 ** 3
MIB = 1024 ** 2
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


def probe_for(checks) -> dict:
    """Merge what the requirements need into one request to the guest."""
    probe: dict = {}
    for check in checks:
        for key, value in check.needs.items():
            if key == "storage":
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
        return _missing(entry, path) or (entry["type"] == kind, f"{path} is "
                                         + {"dir": "a directory", "file": "a regular file",
                                            "symlink": "a symbolic link"}.get(entry["type"], "something else"))

    return Check(key=f"type:{path}", requirement=f"{path} exists and is {noun}", expected=noun, test=test,
                 needs={"paths": [path]}, concept="object type",
                 explanation="Check what the object is as well as that the name exists.", **meta)


def owned(path, owner=None, group=None, **meta):
    wanted = ", ".join(x for x in (f"user {owner}" if owner else "", f"group {group}" if group else "") if x)

    def test(facts, _):
        entry = _path(facts, path)
        return _missing(entry, path) or (
            (owner is None or entry["owner"] == owner) and (group is None or entry["group"] == group),
            f"owned by {entry['owner']}:{entry['group']}")

    return Check(key=f"owner:{path}", requirement=f"{path} belongs to {wanted}", expected=wanted, test=test,
                 needs={"paths": [path]}, concept="ownership",
                 explanation="Ownership decides which of the three permission classes applies to each user.", **meta)


def mode_is(path, mode, **meta):
    def test(facts, _):
        entry = _path(facts, path)
        return _missing(entry, path) or (entry["mode"] == mode, f"mode {octal(entry['mode'])}")

    return Check(key=f"mode:{path}", requirement=f"{path} has mode {octal(mode)}", expected=f"mode {octal(mode)}",
                 test=test, needs={"paths": [path]}, concept="mode bits",
                 explanation="All twelve bits count, including SetUID, SetGID and sticky in the leading digit.",
                 **meta)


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

    return Check(key="no-other", requirement="'Other' has no permissions", expected="nothing for other", test=test,
                 needs={"paths": list(paths)}, concept="permission classes",
                 explanation="Access for particular people should come through a user or group class.", weight=0,
                 **meta)


def no_acl(paths, **meta):
    def test(facts, _):
        found = []
        for path in paths:
            entry = _path(facts, path)
            if entry["exists"] and (entry["acl"] or entry["default_acl"]):
                found.append(path)
        return not found, f"extra ACL entries on {', '.join(found)}" if found else "no ACL entries"

    return Check(key="no-acl", requirement="No ACLs are used", expected="only owner, group and other", test=test,
                 needs={"paths": list(paths)}, concept="access control lists",
                 explanation="This task asks for a solution with ownership and mode bits alone.", weight=0, **meta)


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
    return Check(key=f"access:{key}", requirement=f"{user} {verb}", expected=f"{user} {verb}", test=test,
                 needs=needs, concept="effective access",
                 explanation="Access needs search permission on every directory of the path, then the bits of "
                             "exactly one class on the object itself.", **meta)


def through_group(user, path, group, **meta):
    normal = " ".join((user, "r", path, ""))
    removed = " ".join((user, "r", path, group))

    def test(facts, _):
        now, without = facts["access"][normal], facts["access"][removed]
        if now is None or without is None:
            return False, f"{user} or the group {group} could not be tested"
        if not now:
            return False, f"{user} cannot read {path}"
        return (not without, f"{user} could still read it without {group}" if without
                else f"{user} reads it as a member of {group}")

    return Check(key=f"via:{user}:{path}", requirement=f"{user}'s access comes from the group {group}",
                 expected=f"membership of {group} is what grants it", test=test,
                 needs={"access": [{"user": user, "op": "r", "path": path},
                                   {"user": user, "op": "r", "path": path, "without": group}]},
                 concept="group based access",
                 explanation="Granting through a group means the next team member needs only the membership.", **meta)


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

    requirement = (f"{user}'s group memberships are unchanged" if exact
                   else f"{user} keeps every group they had")
    meta.setdefault("weight", 0)
    return Check(key=f"groups:{user}", requirement=requirement, expected=", ".join(wanted), test=test,
                 needs={"users": [user]}, concept="group membership",
                 explanation="usermod -G replaces the supplementary group list; appending needs -a as well.", **meta)


def contents(path, sha256, **meta):
    def test(facts, _):
        entry = _path(facts, path)
        if not entry["exists"] or entry["type"] != "file":
            return False, f"{path} is gone"
        found = entry.get("sha256")
        return found == sha256, "contents unchanged" if found == sha256 else "contents changed"

    meta.setdefault("weight", 0)
    meta.setdefault("critical", True)
    return Check(key=f"data:{path}", requirement=f"The data in {path} is preserved", expected="unchanged contents",
                 test=test, needs={"paths": [path]}, concept="data preservation",
                 explanation="Administration tasks should leave existing data intact.", **meta)


# The drop box is exercised on a disposable copy of the directory, in its own mount namespace.
def dropbox(directory, first, second, behaviour, group, **meta):
    needs = {"sandbox": [{"dir": directory, "first": first, "second": second}]}
    texts = {
        "create": (f"Members can create files in {directory}", "both members can create a file",
                   "Creating a name needs write and search permission on the directory."),
        "inherit": (f"New files in {directory} belong to {group}", f"group {group}",
                    "A directory's SetGID bit passes its group to what is created inside."),
        "protect": (f"A member cannot delete or rename another member's file in {directory}",
                    "delete and rename are refused",
                    "Deleting and renaming are changes to the directory, not the file. The sticky bit limits them."),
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
        ok = not seen["other_deleted"] and not seen["other_renamed"]
        return ok, "refused" if ok else "another member could remove or rename it"

    requirement, expected, explanation = texts[behaviour]
    return Check(key=f"dropbox:{behaviour}", requirement=requirement, expected=expected, test=test, needs=needs,
                 concept={"create": "directory permissions", "inherit": "SetGID on directories",
                          "protect": "sticky bit"}[behaviour], explanation=explanation, **meta)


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
        d["name"] == device and d["parent"] == disk["name"] for d in _storage(facts, "disks"))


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

    return Check(key="lv-size", requirement=f"Logical volume {group}/{volume} is {_gib(mib * MIB)}",
                 expected=_gib(mib * MIB), test=test, needs=STORE, concept="logical volume size",
                 explanation="lvcreate and lvextend work in whole extents; + adds to the current size, without "
                             "it the figure is the new total.", **meta)


def extent_size(group, mib, **meta):
    def test(facts, _):
        found = next((g for g in _storage(facts, "vgs") if g["vg"] == group), None)
        if found is None:
            return False, f"there is no volume group {group}"
        return found["extent"] == mib * MIB, f"{found['extent'] / MIB:g} MiB"

    return Check(key="extent", requirement=f"{group} uses {mib} MiB extents", expected=f"{mib} MiB", test=test,
                 needs=STORE, concept="extent size",
                 explanation="The extent size is chosen when the volume group is created.", **meta)


def group_on(group, serial, size_gib, **meta):
    def test(facts, _):
        disk, devices = _disk(facts, serial), _group_devices(facts, group)
        if disk is None:
            raise Unknown
        if not devices:
            return False, f"there is no volume group {group}"
        ok = all(_on_disk(facts, device, disk) for device in devices)
        return ok, f"physical volumes: {', '.join(devices)}"

    return Check(key="group-disk", requirement=f"Volume group {group} is built only on the {size_gib} GiB disk",
                 expected=f"only the {size_gib} GiB disk", test=test, needs=STORE, concept="physical volumes",
                 explanation="Identify a disk by size and serial before writing to it; names can differ.", **meta)


def pv_is_partition(group, serial, size_mib, **meta):
    def test(facts, _):
        disk, devices = _disk(facts, serial), _group_devices(facts, group)
        if disk is None:
            raise Unknown
        parts = [d for d in _storage(facts, "disks")
                 if d["type"] == "part" and d["parent"] == disk["name"] and d["name"] in devices]
        if not parts:
            return False, f"no partition of that disk is a physical volume of {group}"
        ok = disk["pttype"] == "gpt" and len(parts) == 1 and abs(parts[0]["size"] - size_mib * MIB) <= 16 * MIB
        return ok, f"{disk['pttype'] or 'no'} table, partition of {_gib(parts[0]['size'])}"

    return Check(key="partition", requirement=f"The physical volume is a GPT partition of {_gib(size_mib * MIB)}",
                 expected=f"GPT, {_gib(size_mib * MIB)}", test=test, needs=STORE, concept="GPT partitioning",
                 explanation="A partition table divides a disk; LVM then uses a partition like a small disk. "
                             "GB and GiB are different units.", **meta)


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
    return Check(key="reserved-disk", requirement=f"The reserved {size_gib} GiB disk is untouched",
                 expected="no signature or partition", test=test, needs=STORE, concept="choosing the right device",
                 explanation="Writing to the wrong device destroys data. Look before every write.", **meta)


def only_disks(group, serials, **meta):
    def test(facts, _):
        disks = [_disk(facts, s) for s in serials]
        if None in disks:
            raise Unknown
        devices = _group_devices(facts, group)
        ok = bool(devices) and all(any(_on_disk(facts, d, disk) for disk in disks) for d in devices)
        return ok, f"physical volumes: {', '.join(devices) or 'none'}"

    meta.setdefault("weight", 0)
    return Check(key="no-new-disks", requirement=f"No disks were added to {group}", expected="same disks",
                 test=test, needs=STORE, concept="exercise constraints",
                 explanation="Use the free space the group already has.", **meta)


def mounted(mount, fs, group, volume, key="mounted", stage=CURRENT, **meta):
    def test(facts, _):
        entry, found = facts["mounts"][mount], _lv(facts, group, volume)
        if not entry["mounted"]:
            return False, f"nothing is mounted on {mount}"
        ok = (found is not None and entry["device"] == found["dm"] and entry["fstype"] == fs
              and "ro" not in entry["options"].split(","))
        return ok, f"{entry['fstype']} from {entry['source']}" + (
            ", read-only" if "ro" in entry["options"].split(",") else "")

    after = " again after a reboot" if stage == REBOOT else ""
    return Check(key=key, requirement=f"{group}/{volume} is mounted on {mount} as {fs}{after}",
                 expected=f"{fs} on {mount}, read-write{after}", test=test,
                 needs={"mounts": [mount], **STORE}, stage=stage,
                 concept="persistent mounts" if stage == REBOOT else "file system mounting",
                 explanation="A mount made by hand lasts until reboot. /etc/fstab is what mounts it at boot."
                 if stage == REBOOT else "A file system must be created on the volume and then mounted.", **meta)


def in_fstab(mount, **meta):
    def test(facts, _):
        entry = facts["mounts"][mount]
        return entry["fstab"], "an fstab entry exists" if entry["fstab"] else "no fstab entry"

    return Check(key="fstab", requirement=f"/etc/fstab has an entry for {mount}", expected="an fstab entry",
                 test=test, needs={"mounts": [mount]}, concept="persistent mounts",
                 explanation="Without an entry nothing mounts the file system at the next boot.", **meta)


def fs_fills(mount, group, volume, min_mib=0, **meta):
    """The file system must have grown with its volume, to the size asked for if one was.
    Its own metadata takes a little."""
    def test(facts, _):
        entry, found = facts["mounts"][mount], _lv(facts, group, volume)
        if found is None:
            return False, f"there is no logical volume {group}/{volume}"
        if not entry["mounted"] or entry["device"] != found["dm"]:
            return False, f"{group}/{volume} is not mounted on {mount}"
        return (entry["size"] >= max(found["size"], min_mib * MIB) * 0.9,
                f"the volume is {_gib(found['size'])}, the file system {_gib(entry['size'])}")

    wanted = f"is {_gib(min_mib * MIB)}, the whole volume" if min_mib else "uses the whole volume"
    return Check(key="fs-size", requirement=f"The file system on {mount} {wanted}",
                 expected="file system as large as the volume, less overhead", test=test,
                 needs={"mounts": [mount], **STORE}, concept="file system growth",
                 explanation="Enlarging a logical volume does not tell the file system, which records its own "
                             "size.", **meta)


def not_shrunk(group, volume, mib, **meta):
    def test(facts, _):
        found = _lv(facts, group, volume)
        if found is None:
            return False, f"there is no logical volume {group}/{volume}"
        return found["size"] >= mib * MIB, _gib(found["size"])

    meta.setdefault("weight", 0)
    return Check(key="lv-kept", requirement=f"{group}/{volume} keeps its size", expected=_gib(mib * MIB),
                 test=test, needs=STORE, concept="exercise constraints",
                 explanation="The fix is above the volume, not in it.", **meta)


def not_recreated(mount, group, volume, **meta):
    """Compare identities with those recorded when the exercise was prepared."""
    def test(facts, baseline):
        now = (_lv(facts, group, volume), facts["mounts"][mount].get("uuid"),
               next((g for g in _storage(facts, "vgs") if g["vg"] == group), None))
        try:
            was = (_lv(baseline, group, volume), baseline["mounts"][mount]["uuid"],
                   next(g for g in _storage(baseline, "vgs") if g["vg"] == group))
        except (KeyError, TypeError, StopIteration, Unknown):
            return None, "the starting state was not recorded"
        if was[0] is None:
            return None, "the starting state was not recorded"
        if now[0] is None or now[2] is None:
            return False, "the volume or its group is gone"
        changed = [name for name, a, b in (("volume group", was[2]["uuid"], now[2]["uuid"]),
                                           ("logical volume", was[0]["uuid"], now[0]["uuid"])) if a != b]
        if now[1] is not None and was[1] != now[1]:
            changed.append("file system")
        return not changed, f"recreated: {', '.join(changed)}" if changed else "same volume and file system"

    return Check(key="same-volume", requirement="The volume group, volume and file system were not recreated",
                 expected="the same identifiers as at the start", test=test, needs={"mounts": [mount], **STORE},
                 concept="data preservation", weight=0, critical=True,
                 explanation="Recreating a volume or file system discards what it held.", **meta)


def unverifiable(key, requirement, why, **meta):
    """A rule about what happened on the way, which the final state cannot show."""
    return Check(key=key, requirement=requirement, expected="(a rule about how you work)",
                 test=lambda facts, baseline: (None, why), concept="exercise constraints", weight=0,
                 mandatory=False, explanation="This is stated as a rule of the task but is not graded.", **meta)
