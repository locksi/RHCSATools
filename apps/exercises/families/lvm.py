"""LVM: provision, expand, and find out why a file system did not grow."""
import hashlib
import random

from .. import checks as c
from .base import Exercise, Prompt, complete_solution, early

KEY = "lvm"
TITLE = "Logical volume management"
SCENARIOS = {1: ("new-volume", "partitioned", "by-extents", "mount-existing", "swap"),
             2: ("add-disk", "within-group", "migrate", "retire", "partition-extend", "partition-swap"),
             3: ("xfs-short", "ext4-short", "bad-fstab", "lost-mount", "swapped", "read-only", "swap-lost")}
GROUPS = ["vgdata", "vgapp", "vgstore", "vgarchive", "vgshared", "vgproj"]
VOLUMES = ["lvlogs", "lvmedia", "lvreports", "lvcache", "lvrepo", "lvdocs"]
MOUNTS = ["/srv/logs", "/srv/media", "/data/reports", "/data/projects", "/mnt/archive", "/srv/repo"]
DISKS = {"disk1": 10, "disk2": 5}  # GiB, as the storage server template builds them

CONCEPT = """A physical volume is a disk or partition prepared for LVM. A volume group pools physical
volumes and hands out fixed-size extents. A logical volume is a block device built from extents. A file
system is written onto a block device and records its own size.

That last point matters: making the block device bigger does not tell the file system. It has to be grown
as a second step (xfs_growfs for XFS, which takes the mount point; resize2fs for ext4), or both at once with
lvextend -r. XFS can grow but never shrink.

Persistence: /etc/fstab, preferably by UUID. Test with mount -a before any reboot."""

EXAMPLE = """Task: a 500 MiB ext4 volume 'notes' in group 'vgdemo' on the spare disk /dev/vdz.

1. Look first: lsblk, so you never write to a disk in use.
2. Bottom up: pvcreate /dev/vdz; vgcreate vgdemo /dev/vdz; lvcreate -n notes -L 500M vgdemo
3. A file system, then somewhere to see it: mkfs.ext4 /dev/vgdemo/notes; mkdir /srv/notes
4. Persist it: add '/dev/vgdemo/notes /srv/notes ext4 defaults 0 0' to /etc/fstab
5. Prove it before rebooting: mount -a, then findmnt /srv/notes"""

PROMPTS = (
    Prompt("layer", "lvs shows the new size but df does not. Which layer is responsible, and why?",
           "The file system. It stores its own size in its metadata and was not told the block device grew.",
           ("I named the file system", "I explained that the sizes are recorded separately",
            "I named how to grow it for this file system type")),
    Prompt("space", "What happens if the volume group has too little free space for an extension, and how "
                    "would you proceed?",
           "lvextend refuses and changes nothing. Add another physical volume with vgextend (after "
           "pvcreate), or reduce the request; check free extents with vgs.",
           ("I said the command fails without changing data", "I said how to check free space",
            "I said how to add capacity")),
    Prompt("reboot", "Why might a mounted volume be gone after a reboot?",
           "Mounting by hand is not persistent. Without an fstab entry (by UUID or the stable LVM path) "
           "nothing mounts it at boot; a wrong entry can also stop the boot.",
           ("I mentioned /etc/fstab", "I said how to test the entry before rebooting")),
)


def _mounted(mount, fs):
    return (f"{fs} mounted on {mount}", f"test \"$(findmnt -no FSTYPE {mount})\" = {fs}")


def _persistent(mount):
    return (f"{mount} is mounted again from fstab",
            f"umount {mount} && mount -a && findmnt -no TARGET {mount} >/dev/null")


def _size_at_least(mount, gib_tenths):
    want = int(gib_tenths * 1024 ** 3 / 10 * 0.9)  # file system overhead
    return (f"the file system on {mount} is at least {gib_tenths / 10:g} GiB",
            f"test \"$(df -B1 --output=size {mount} | tail -1)\" -ge {want}")


def _lv(group, volume):
    return (f"logical volume {group}/{volume} exists", f"lvs {group}/{volume} >/dev/null")


KEPT = "grep -q 'keep me' {}/important.txt"


def _disk(name):
    return f"/dev/disk/by-id/virtio-{name}"


def generate(level: int, scenario: str, seed: int) -> Exercise:
    rng = random.Random(f"{KEY}/{level}/{scenario}/{seed}")
    group, volume, mount = rng.choice(GROUPS), rng.choice(VOLUMES), rng.choice(MOUNTS)
    build = {(1, "new-volume"): _new_volume, (1, "partitioned"): _partitioned, (2, "add-disk"): _add_disk,
             (2, "within-group"): _within_group, (3, "xfs-short"): _short, (3, "ext4-short"): _short,
             (1, "by-extents"): _by_extents, (1, "mount-existing"): _mount_existing, (1, "swap"): _swap,
             (2, "migrate"): _migrate, (2, "retire"): _retire, (2, "partition-extend"): _partition_extend,
             (3, "bad-fstab"): _bad_fstab, (3, "lost-mount"): _lost_mount, (3, "swapped"): _swapped,
             (3, "read-only"): _read_only, (2, "partition-swap"): _partition_swap,
             (3, "swap-lost"): _swap_lost}
    parts = build[(level, scenario)](rng=rng, group=group, volume=volume, mount=mount, scenario=scenario)
    reference = parts.pop("reference")
    hints = (*parts.pop("hints"), complete_solution(reference))
    return Exercise(
        family=KEY, level=level, scenario_key=scenario, seed=seed, reference=tuple(reference), hints=hints,
        difficulty={1: "Foundation", 2: "Intermediate", 3: "Challenging"}[level], concept=CONCEPT,
        prompts=PROMPTS, template="storage", example=EXAMPLE, minutes={1: 15, 2: 20, 3: 25}[level],
        wrong=parts.pop("wrong", None) or early(reference),
        manuals=("lsblk(8)", "lvm(8)", "vgextend(8)", "lvextend(8)", "xfs_growfs(8)", "resize2fs(8)", "fstab(5)",
                 "pvmove(8)", "lvremove(8)", "mkswap(8)", "mount(8)"),
        requires=("sudo", "pvcreate", "vgcreate", "lvcreate", "mkfs.xfs", "mkfs.ext4", "parted", "findmnt"),
        packages=("lvm2", "xfsprogs", "e2fsprogs", "util-linux", "parted", "sudo"), **parts)


DATA_SHA256 = hashlib.sha256(b"Exercise data: keep me.\n").hexdigest()


def _kept(mount, group, volume, skills):
    return c.contents(f"{mount}/important.txt", DATA_SHA256, volume=(mount, group, volume), area="Preserving data",
                      skills=skills)


def _persists(mount, fs, group, volume, **meta):
    """Judged after a controlled reboot."""
    return c.mounted(mount, fs, group, volume, key="persisted", stage=c.REBOOT, area="/etc/fstab",
                     skills=("fs.fstab",) if meta.get("weight", 2) else ("fs.grow",), **meta)


def _diagram(groups=(), volumes=()):
    """The starting layout, drawn from the exercise definition. It is not read from the machine."""
    return {"kind": "lvm", "disks": [{"name": n, "size_gib": s} for n, s in DISKS.items()],
            "groups": list(groups), "volumes": list(volumes)}


def _new_volume(*, rng, group, volume, mount, **_):
    disk = rng.choice(("disk1", "disk2"))
    other = "disk2" if disk == "disk1" else "disk1"
    size = rng.choice((1, 2, 3))
    extent = rng.choice((8, 16))
    device = f"/dev/{group}/{volume}"
    return {
        "title": f"Provision {mount}",
        "scenario": f"A new service needs its own volume at {mount}. The server has two empty virtual disks "
                    f"of {DISKS['disk1']} GiB and {DISKS['disk2']} GiB.",
        "requirements": (f"Use only the {DISKS[disk]} GiB disk. The {DISKS[other]} GiB disk is reserved.",
                         f"Volume group {group} with a {extent} MiB extent size.",
                         f"Logical volume {volume} of {size} GiB.",
                         f"An XFS file system on it, mounted at {mount}.",
                         "The mount survives a reboot."),
        "constraints": ("Identify the disks yourself before writing to one.",),
        "learning": ("Identify block devices", "Build PV, VG and LV", "Mount persistently"),
        "skills": ("storage.devices", "lvm.pv", "lvm.vg", "lvm.lv", "fs.create", "fs.fstab"),
        "prediction": "Before you type: list the layers you will build, bottom to top.",
        "setup": {},
        "reference": [f"sudo pvcreate {_disk(disk)}", f"sudo vgcreate -s {extent}M {group} {_disk(disk)}",
                      f"sudo lvcreate -n {volume} -L {size}G {group}", f"sudo mkfs.xfs {device}",
                      f"sudo mkdir -p {mount}",
                      f"echo '{device} {mount} xfs defaults 0 0' | sudo tee -a /etc/fstab",
                      "sudo systemctl daemon-reload", "sudo mount -a"],
        "verify": (_lv(group, volume), _mounted(mount, "xfs"), _persistent(mount),
                   ("extent size", f"test \"$(vgs --noheadings --nosuffix --units m -o vg_extent_size {group} | "
                                   f"tr -d ' ')\" = {extent}.00"),
                   ("the reserved disk is untouched", f"! blkid -p {_disk(other)}")),
        "checks": (
            c.group_on(group, disk, DISKS[disk], area="Identifying block devices",
                       skills=("storage.devices", "lvm.pv")),
            c.extent_size(group, extent, area="Volume groups", skills=("lvm.vg",)),
            c.lv_size(group, volume, size * 1024, area="Logical volumes", skills=("lvm.lv",)),
            c.mounted(mount, "xfs", group, volume, area="File systems and mounting", skills=("fs.create",)),
            c.in_fstab(mount, area="/etc/fstab", skills=("fs.fstab",)),
            _persists(mount, "xfs", group, volume),
            c.disk_untouched(other, DISKS[other], area="Identifying block devices", skills=("storage.devices",))),
        "hints": ("Storage is built in layers. Which device is which? Sizes and serials tell them apart.",
                  "lsblk -o NAME,SIZE,SERIAL,FSTYPE; man pvcreate, vgcreate (look for extent size), lvcreate.",
                  "pvcreate, vgcreate -s, lvcreate -n -L, mkfs.xfs, /etc/fstab, mount -a.",
                  f"sudo vgcreate -s {extent}M {group} /dev/vdX; sudo lvcreate -n {volume} -L ?G {group}"),
        "diagram": _diagram(),
    }


def _partitioned(*, rng, group, volume, mount, **_):
    part = rng.choice((4, 5, 6))
    size = rng.choice((1, 2, 3))
    device = f"/dev/{group}/{volume}"
    return {
        "title": f"Partition, then provision {mount}",
        "scenario": f"Company policy: LVM sits on partitions, not whole disks. {mount} needs a new volume on "
                    f"the {DISKS['disk1']} GiB disk, leaving the rest of that disk free for later.",
        "requirements": (f"A GPT partition of {part} GiB on the {DISKS['disk1']} GiB disk, used as the "
                         "physical volume.",
                         f"Volume group {group} and logical volume {volume} of {size} GiB.",
                         f"An ext4 file system mounted at {mount}, persistent across reboots."),
        "constraints": ("Do not use the other disk.",),
        "learning": ("Create a GPT partition", "Use it as a physical volume", "Mount persistently"),
        "skills": ("storage.devices", "storage.gpt", "lvm.pv", "lvm.vg", "lvm.lv", "fs.create", "fs.fstab"),
        "prediction": "Before you type: which device name will the new partition have?",
        "setup": {},
        "reference": [f"sudo parted -s {_disk('disk1')} mklabel gpt mkpart lvm 1MiB {part * 1024 + 1}MiB "
                      "set 1 lvm on",
                      "sudo udevadm settle", f"sudo pvcreate {_disk('disk1')}-part1",
                      f"sudo vgcreate {group} {_disk('disk1')}-part1",
                      f"sudo lvcreate -n {volume} -L {size}G {group}", f"sudo mkfs.ext4 {device}",
                      f"sudo mkdir -p {mount}",
                      f"echo '{device} {mount} ext4 defaults 0 0' | sudo tee -a /etc/fstab",
                      "sudo systemctl daemon-reload", "sudo mount -a"],
        "verify": (_lv(group, volume), _mounted(mount, "ext4"), _persistent(mount),
                   ("the physical volume is a partition",
                    f"lsblk -no TYPE $(pvs --noheadings -o pv_name -S vg_name={group}) | grep -q part")),
        "checks": (
            c.pv_is_partition(group, "disk1", part * 1024, area="GPT partitions",
                              skills=("storage.gpt", "lvm.pv")),
            c.group_on(group, "disk1", DISKS["disk1"], area="Volume groups", skills=("lvm.vg", "storage.devices")),
            c.lv_size(group, volume, size * 1024, area="Logical volumes", skills=("lvm.lv",)),
            c.mounted(mount, "ext4", group, volume, area="File systems and mounting",
                      skills=("fs.fstab", "fs.create")),
            c.in_fstab(mount, area="/etc/fstab", skills=("fs.fstab",)),
            _persists(mount, "ext4", group, volume),
            c.disk_untouched("disk2", DISKS["disk2"], area="Identifying block devices",
                             skills=("storage.devices",))),
        "hints": ("A partition table comes first; LVM then treats the partition like a small disk.",
                  "man parted (mklabel, mkpart, set), then the LVM manual pages.",
                  "parted, pvcreate on the partition, vgcreate, lvcreate, mkfs.ext4, fstab.",
                  "sudo parted -s /dev/vdX mklabel gpt mkpart lvm 1MiB ?MiB set 1 lvm on"),
        "diagram": _diagram(),
    }


def _add_disk(*, rng, group, volume, mount, **_):
    start = rng.choice((2, 3))
    target = rng.choice((7, 8, 9))
    device = f"/dev/{group}/{volume}"
    return {
        "title": f"{mount} is running out of space",
        "scenario": f"{mount} sits on {group}/{volume}, {start} GiB, on the {DISKS['disk2']} GiB disk. It "
                    f"must be much larger, and the {DISKS['disk1']} GiB disk is unused.",
        "requirements": (f"{volume} and its file system are {target} GiB.",
                         "Existing files are kept.", "The volume stays mounted persistently."),
        "constraints": ("Do not recreate the volume group, volume or file system.",),
        "learning": ("Check free space in a volume group", "Extend the group, the volume and the file system"),
        "skills": ("lvm.vg", "lvm.extend_lv", "fs.grow"),
        "prediction": "Before you type: will the extension fit in the volume group as it is?",
        "setup": {"volumes": {"groups": [{"name": group, "disks": ["disk2"]}],
                              "volumes": [{"group": group, "name": volume, "size_mib": start * 1024,
                                           "fs": "xfs", "mount": mount, "persist": True}]}},
        "reference": [f"sudo pvcreate {_disk('disk1')}", f"sudo vgextend {group} {_disk('disk1')}",
                      f"sudo lvextend -r -L {target}G {device}"],
        "verify": (_size_at_least(mount, target * 10), ("files kept", KEPT.format(mount)), _persistent(mount)),
        "checks": (
            c.lv_size(group, volume, target * 1024, area="Extending volume groups and volumes",
                      skills=("lvm.vg", "lvm.extend_lv")),
            c.fs_fills(mount, group, volume, min_mib=target * 1024, area="Growing file systems", skills=("fs.grow",)),
            c.mounted(mount, "xfs", group, volume, weight=0, area="Mounting", skills=("fs.grow",)),
            c.in_fstab(mount, weight=0, area="/etc/fstab", skills=("fs.grow",)),
            _persists(mount, "xfs", group, volume, weight=0),
            _kept(mount, group, volume, ("lvm.extend_lv", "fs.grow")),
            c.not_recreated(mount, group, volume, area="Preserving data", skills=("lvm.extend_lv",))),
        "hints": ("How much room does the group have? Capacity is added one layer at a time.",
                  "vgs and pvs; man vgextend and man lvextend (look for --resizefs).",
                  "pvcreate, vgextend, then lvextend with the option that grows the file system too.",
                  f"sudo vgextend {group} /dev/vdX; sudo lvextend -r -L ?G {device}"),
        "diagram": _diagram([{"name": group, "disks": ["disk2"]}],
                            [{"group": group, "name": volume, "size_gib": start, "fs": "xfs",
                              "mount": mount}]),
    }


def _within_group(*, rng, group, volume, mount, **_):
    start = rng.choice((1, 2))
    add = rng.choice((1536, 2048, 2560))
    device = f"/dev/{group}/{volume}"
    total_tenths = int((start * 1024 + add) * 10 / 1024)
    return {
        "title": f"Add {add} MiB to {mount}",
        "scenario": f"{mount} is an ext4 file system on {group}/{volume}, {start} GiB. Its owners have asked "
                    "for more room and the volume group has free space.",
        "requirements": (f"Make the volume {add} MiB larger than it is now, and the file system with it.",
                         "Existing files are kept.", "The volume stays mounted persistently."),
        "constraints": ("The file system stays mounted while you work.",
                        "Do not add disks to the group."),
        "learning": ("Relative and absolute sizes", "Online ext4 growth"),
        "skills": ("lvm.extend_lv", "fs.grow"),
        "prediction": "Before you type: what size will df report afterwards?",
        "setup": {"volumes": {"groups": [{"name": group, "disks": ["disk1"]}],
                              "volumes": [{"group": group, "name": volume, "size_mib": start * 1024,
                                           "fs": "ext4", "mount": mount, "persist": True}]}},
        "reference": [f"sudo lvextend -r -L +{add}M {device}"],
        "verify": (_size_at_least(mount, total_tenths), ("files kept", KEPT.format(mount)), _persistent(mount)),
        "checks": (
            c.lv_size(group, volume, start * 1024 + add, area="Relative sizes in lvextend",
                      skills=("lvm.extend_lv",)),
            c.fs_fills(mount, group, volume, min_mib=start * 1024 + add, area="Growing file systems",
                       skills=("fs.grow",)),
            c.mounted(mount, "ext4", group, volume, weight=0, area="Mounting", skills=("fs.grow",)),
            c.in_fstab(mount, weight=0, area="/etc/fstab", skills=("fs.grow",)),
            _persists(mount, "ext4", group, volume, weight=0),
            _kept(mount, group, volume, ("lvm.extend_lv", "fs.grow")),
            c.only_disks(group, ["disk1"], area="Exercise constraints", skills=("lvm.extend_lv",)),
            c.not_recreated(mount, group, volume, area="Preserving data", skills=("lvm.extend_lv",)),
            c.unverifiable("stayed-mounted", "The file system stayed mounted while you worked",
                           "The final state cannot show what was mounted during the work.",
                           area="Exercise constraints", skills=())),
        "hints": ("Two things must grow: the block device and the file system on it.",
                  "man lvextend: the meaning of + in -L, and --resizefs.", "lvextend with -r.",
                  f"sudo lvextend -r -L +?M {device}"),
        "diagram": _diagram([{"name": group, "disks": ["disk1"]}],
                            [{"group": group, "name": volume, "size_gib": start, "fs": "ext4",
                              "mount": mount}]),
    }


def _short(*, rng, group, volume, mount, scenario, **_):
    fs = "xfs" if scenario == "xfs-short" else "ext4"
    start = rng.choice((1, 2))
    add = rng.choice((2, 3))
    device = f"/dev/{group}/{volume}"
    grow = f"sudo xfs_growfs {mount}" if fs == "xfs" else f"sudo resize2fs {device}"
    return {
        "title": f"The extra space on {mount} never appeared",
        "scenario": f"A colleague says they enlarged {group}/{volume} yesterday, but users of {mount} still "
                    "see the old capacity and are getting 'No space left' warnings.",
        "requirements": (f"Users of {mount} can use all the space the logical volume has.",
                         "Existing files are kept.", "The volume stays mounted persistently."),
        "constraints": ("Do not recreate the file system.", "Do not add disks."),
        "learning": ("Compare the size at each layer", "Grow the right layer for the file system type"),
        "skills": ("storage.troubleshoot", "fs.grow"),
        "prediction": "Before you type: which layers will you compare, with which commands?",
        "setup": {"volumes": {"groups": [{"name": group, "disks": ["disk1"]}],
                              "volumes": [{"group": group, "name": volume, "size_mib": start * 1024,
                                           "fs": fs, "mount": mount, "persist": True}],
                              "extend": [{"group": group, "name": volume, "add_mib": add * 1024}]}},
        "reference": [grow],
        "verify": (_size_at_least(mount, (start + add) * 10), ("files kept", KEPT.format(mount)),
                   _persistent(mount)),
        "checks": (
            c.fs_fills(mount, group, volume, area="Growing file systems",
                       skills=("storage.troubleshoot", "fs.grow")),
            c.not_shrunk(group, volume, (start + add) * 1024, area="Exercise constraints",
                         skills=("storage.troubleshoot",)),
            c.mounted(mount, fs, group, volume, weight=0, area="Mounting", skills=("fs.grow",)),
            c.in_fstab(mount, weight=0, area="/etc/fstab", skills=("fs.grow",)),
            _persists(mount, fs, group, volume, weight=0),
            _kept(mount, group, volume, ("storage.troubleshoot",)),
            c.only_disks(group, ["disk1"], area="Exercise constraints", skills=("storage.troubleshoot",)),
            c.not_recreated(mount, group, volume, area="Preserving data", skills=("storage.troubleshoot",))),
        "hints": ("Ask each layer how big it thinks it is, and find where the numbers stop agreeing.",
                  "lvs, lsblk, df -h; findmnt shows the file system type.",
                  "The tool that grows a file system depends on its type: xfs_growfs or resize2fs.",
                  "XFS is grown by mount point, ext4 by device."),
        "diagram": _diagram([{"name": group, "disks": ["disk1"]}],
                            [{"group": group, "name": volume, "size_gib": None, "fs": fs, "mount": mount}]),
    }


def _data(marker=""):
    return hashlib.sha256(("Exercise data: keep me.\n" + (f"Belongs to: {marker}\n" if marker else "")).encode()
                          ).hexdigest()


def _volume(group, name, mount, size_mib, fs, persist=True, **extra):
    return {"group": group, "name": name, "size_mib": size_mib, "fs": fs, "mount": mount, "persist": persist,
            **extra}


def _layout(groups, volumes, **extra):
    return {"volumes": {"groups": [{"name": n, "disks": d, **extra} for n, d in groups], "volumes": volumes}}


def _drawn(groups, volumes):
    return _diagram([{"name": n, "disks": d} for n, d in groups],
                    [{"group": v["group"], "name": v["name"], "size_gib": round(v["size_mib"] / 1024, 2),
                      "fs": v["fs"], "mount": v["mount"]} for v in volumes])


def _fstab_line(group, volume, mount, fs, options="defaults"):
    return f"echo '/dev/{group}/{volume} {mount} {fs} {options} 0 0' | sudo tee -a /etc/fstab"


def _second(rng, pool, taken):
    return rng.choice([x for x in pool if x != taken])


def _by_extents(*, rng, group, volume, mount, **_):
    count = rng.choice((250, 300, 400))
    size = count * 4
    groups = [(group, ["disk1"])]
    return {
        "title": f"{count} extents for {mount}",
        "scenario": f"The volume group {group} already exists and is empty. A developer has asked for a volume "
                    f"of exactly {count} extents at {mount}.",
        "requirements": (f"Logical volume {volume} in {group}, exactly {count} extents long.",
                         f"An ext4 file system mounted at {mount}, persistent across reboots."),
        "constraints": ("Do not add disks to the group or recreate it.",),
        "learning": ("Extents as the unit of allocation", "Create, format and mount a volume"),
        "skills": ("lvm.concepts", "lvm.lv", "fs.create", "fs.mount", "fs.fstab"),
        "prediction": "Before you type: how large will the volume be, given the group's extent size?",
        "setup": _layout(groups, []),
        "reference": [f"sudo lvcreate -n {volume} -l {count} {group}", f"sudo mkfs.ext4 /dev/{group}/{volume}",
                      f"sudo mkdir -p {mount}", _fstab_line(group, volume, mount, "ext4"),
                      "sudo systemctl daemon-reload", "sudo mount -a"],
        "verify": (_lv(group, volume), _mounted(mount, "ext4"), _persistent(mount),
                   ("size", f"test \"$(lvs --noheadings --nosuffix --units m -o lv_size {group}/{volume} | "
                            f"tr -d ' ')\" = {size}.00")),
        "checks": (
            c.lv_extents(group, volume, count, area="Extents", skills=("lvm.lv", "lvm.concepts")),
            c.mounted(mount, "ext4", group, volume, area="File systems and mounting",
                      skills=("fs.create", "fs.mount")),
            c.in_fstab(mount, area="/etc/fstab", skills=("fs.fstab",)),
            _persists(mount, "ext4", group, volume),
            c.only_disks(group, ["disk1"], area="Exercise constraints", skills=("lvm.lv",)),
            c.disk_untouched("disk2", DISKS["disk2"], area="Identifying block devices", skills=("lvm.lv",))),
        "hints": ("lvcreate accepts a size or a count of extents; the letters differ only in case.",
                  "man lvcreate: -l and -L. vgs -o +vg_extent_size shows the extent size.",
                  "lvcreate -l, mkfs.ext4, fstab, mount -a.", f"sudo lvcreate -n {volume} -l ??? {group}"),
        "diagram": _drawn(groups, []),
    }


def _mount_existing(*, rng, group, volume, mount, **_):
    fs = rng.choice(("xfs", "ext4"))
    groups = [(group, ["disk1"])]
    volumes = [_volume(group, volume, mount, rng.choice((1, 2)) * 1024, fs, persist=False, mounted=False)]
    return {
        "title": f"Bring {volume} into service at {mount}",
        "scenario": f"A colleague prepared {group}/{volume} with a file system and copied data onto it, but it "
                    "is not mounted anywhere.",
        "requirements": (f"The volume is mounted on {mount}.",
                         "Its /etc/fstab entry identifies the file system by UUID.",
                         "It is mounted with noexec and nodev, now and after every reboot."),
        "constraints": ("The existing data must be kept: do not format the volume.",),
        "learning": ("Identify a file system by UUID", "Mount options, now and at boot"),
        "skills": ("fs.mount", "fs.fstab"),
        "prediction": "Before you type: which command tells you the file system type and UUID?",
        "setup": _layout(groups, volumes),
        "reference": [f"sudo mkdir -p {mount}",
                      f"echo \"UUID=$(sudo blkid -s UUID -o value /dev/{group}/{volume}) {mount} {fs} "
                      "noexec,nodev 0 0\" | sudo tee -a /etc/fstab",
                      "sudo systemctl daemon-reload", "sudo mount -a"],
        "verify": (_mounted(mount, fs), _persistent(mount), ("data kept", KEPT.format(mount)),
                   ("noexec", f"findmnt -no OPTIONS {mount} | grep -q noexec")),
        "checks": (
            c.mounted(mount, fs, group, volume, area="Mounting", skills=("fs.mount",)),
            c.in_fstab(mount, area="/etc/fstab", skills=("fs.fstab",)),
            c.fstab_by_uuid(mount, area="/etc/fstab", skills=("fs.fstab",)),
            c.fstab_options(mount, ("noexec", "nodev"), area="Mount options", skills=("fs.fstab",)),
            c.live_options(mount, ("noexec", "nodev"), area="Mount options", skills=("fs.mount",)),
            _persists(mount, fs, group, volume),
            _kept(mount, group, volume, ("fs.mount",)),
            c.same_volumes(group, [volume], area="Preserving data", skills=("fs.mount",))),
        "hints": ("Look at what is already on the volume before doing anything to it.",
                  "blkid or lsblk -f; man 5 fstab and man mount (noexec, nodev).",
                  "blkid, edit /etc/fstab, mount -a.", "UUID=...  MOUNTPOINT  TYPE  noexec,nodev  0 0"),
        "diagram": _drawn(groups, volumes),
    }


def _swap(*, rng, group, volume, mount, **_):
    size = rng.choice((512, 768, 1024))
    groups = [(group, ["disk2"])]
    name = "lvswap"
    return {
        "title": f"Add {size} MiB of swap",
        "scenario": f"This server needs more swap. The volume group {group} has free space.",
        "requirements": (f"Logical volume {name} of {size} MiB in {group}, set up as swap.",
                         "It is in use now.", "It is activated automatically at boot."),
        "constraints": ("Do not disturb any existing swap.", "Use only the existing group."),
        "learning": ("Create swap on a logical volume", "Persist swap in fstab"),
        "skills": ("swap.manage", "lvm.lv"),
        "prediction": "Before you type: which command shows the swap in use?",
        "setup": _layout(groups, []),
        "reference": [f"sudo lvcreate -n {name} -L {size}M {group}", f"sudo mkswap /dev/{group}/{name}",
                      f"sudo swapon /dev/{group}/{name}",
                      f"echo '/dev/{group}/{name} none swap defaults 0 0' | sudo tee -a /etc/fstab",
                      "sudo systemctl daemon-reload"],
        "verify": (_lv(group, name), ("swap active", f"swapon --show=NAME --noheadings | xargs -r readlink -f | "
                                                   f"grep -qx \"$(readlink -f /dev/{group}/{name})\""),
                   ("fstab activates it", f"swapoff /dev/{group}/{name} && swapon -a && "
                                          "swapon --show=NAME --noheadings | grep -q .")),
        "checks": (
            c.lv_size(group, name, size, area="Logical volumes", skills=("lvm.lv",)),
            c.swap_active(group, name, area="Swap", skills=("swap.manage",)),
            c.swap_in_fstab(group, name, area="/etc/fstab", skills=("swap.manage",)),
            c.swap_active(group, name, key="swap-persisted", stage=c.REBOOT, area="/etc/fstab",
                          skills=("swap.manage",), follows=("swap-on", "swap-fstab")),
            c.only_disks(group, ["disk2"], area="Exercise constraints", skills=("swap.manage",))),
        "hints": ("Swap has its own signature and its own commands; it is never mounted on a directory.",
                  "man mkswap, man swapon, man 5 fstab.", "lvcreate, mkswap, swapon, fstab.",
                  "fstab: DEVICE none swap defaults 0 0"),
        "diagram": _drawn(groups, []),
    }


def _migrate(*, rng, group, volume, mount, **_):
    fs = rng.choice(("xfs", "ext4"))
    groups = [(group, ["disk2"])]
    volumes = [_volume(group, volume, mount, rng.choice((1, 2)) * 1024, fs)]
    return {
        "title": f"Move {group} off the disk that is being retired",
        "scenario": f"The {DISKS['disk2']} GiB disk under {group} is due to be removed. {mount} is in use. The "
                    f"{DISKS['disk1']} GiB disk is free.",
        "requirements": (f"{group} uses only the {DISKS['disk1']} GiB disk.",
                         f"The {DISKS['disk2']} GiB disk is no longer an LVM physical volume.",
                         f"{mount} still works, with its data, now and after a reboot."),
        "constraints": ("Do not recreate the group, volume or file system.", "Keep the volume mounted."),
        "learning": ("Move extents between physical volumes", "Reduce a volume group safely"),
        "skills": ("lvm.pv", "lvm.vg", "storage.troubleshoot"),
        "prediction": "Before you type: what has to be in the group before anything can move?",
        "setup": _layout(groups, volumes),
        "reference": [f"sudo pvcreate {_disk('disk1')}", f"sudo vgextend {group} {_disk('disk1')}",
                      f"sudo pvmove {_disk('disk2')}", f"sudo vgreduce {group} {_disk('disk2')}",
                      f"sudo pvremove {_disk('disk2')}"],
        "verify": (_mounted(mount, fs), _persistent(mount), ("data kept", KEPT.format(mount)),
                   ("old disk released", f"! pvs {_disk('disk2')} >/dev/null 2>&1")),
        "checks": (
            c.group_on(group, "disk1", DISKS["disk1"], area="Moving data between disks",
                       skills=("lvm.vg", "lvm.pv", "lvm.concepts", "storage.devices")),
            c.disk_released("disk2", DISKS["disk2"], area="Removing physical volumes",
                            skills=("lvm.pv", "lvm.vg")),
            c.mounted(mount, fs, group, volume, weight=0, area="Mounting", skills=("storage.troubleshoot",)),
            _persists(mount, fs, group, volume, weight=0),
            _kept(mount, group, volume, ("storage.troubleshoot",)),
            c.not_recreated(mount, group, volume, area="Preserving data", skills=("storage.troubleshoot",))),
        "hints": ("Data can be moved while it is in use, as long as there is somewhere for it to go.",
                  "man vgextend, pvmove, vgreduce, pvremove.", "Add the new disk, move, remove the old one.",
                  "pvcreate, vgextend, pvmove OLD, vgreduce, pvremove"),
        "diagram": _drawn(groups, volumes),
    }


def _retire(*, rng, group, volume, mount, **_):
    old_volume, old_mount = _second(rng, VOLUMES, volume), _second(rng, MOUNTS, mount)
    target = rng.choice((3072, 3584, 4096))
    fs = rng.choice(("xfs", "ext4"))
    groups = [(group, ["disk2"])]
    volumes = [_volume(group, volume, mount, 2048, fs, marker="live"),
               _volume(group, old_volume, old_mount, 2048, "ext4", marker="old")]
    size = f"{target / 1024:g} GiB"
    return {
        "title": f"Retire {old_volume} and give its space to {volume}",
        "scenario": f"The service behind {old_mount} has been shut down for good. {mount} needs more room, and "
                    f"the group {group} is nearly full.",
        "requirements": (f"{old_mount} is not mounted and has no /etc/fstab entry.",
                         f"The logical volume {old_volume} is removed.",
                         f"{volume} and its file system are {size}.",
                         f"{mount} keeps its data and the server still boots normally."),
        "constraints": ("Do not add disks to the group.", f"Do not recreate {volume}."),
        "learning": ("Remove a volume from the top down", "Reuse the freed extents"),
        "skills": ("lvm.lv", "lvm.extend_lv", "fs.grow", "fs.fstab"),
        "prediction": "Before you type: what happens at boot if the fstab line outlives the volume?",
        "setup": _layout(groups, volumes),
        "reference": [f"sudo umount {old_mount}", f"sudo sed -i '\\# {old_mount} #d' /etc/fstab",
                      "sudo systemctl daemon-reload", f"sudo lvremove -y {group}/{old_volume}",
                      f"sudo lvextend -r -L {target}M /dev/{group}/{volume}"],
        "verify": (_mounted(mount, fs), _persistent(mount), ("data kept", KEPT.format(mount)),
                   ("old volume gone", f"! lvs {group}/{old_volume} >/dev/null 2>&1"),
                   ("no old entry", f"! findmnt --fstab {old_mount} >/dev/null")),
        "checks": (
            c.unused_mount(old_mount, area="/etc/fstab", skills=("fs.fstab",)),
            c.lv_absent(group, old_volume, area="Removing volumes", skills=("lvm.lv",)),
            c.lv_size(group, volume, target, area="Extending volumes", skills=("lvm.extend_lv",)),
            c.fs_fills(mount, group, volume, min_mib=target, area="Growing file systems", skills=("fs.grow",)),
            c.mounted(mount, fs, group, volume, weight=0, area="Mounting", skills=("fs.grow",)),
            _persists(mount, fs, group, volume, weight=0),
            c.contents(f"{mount}/important.txt", _data("live"), volume=(mount, group, volume), area="Preserving data",
                       skills=("lvm.lv",)),
            c.only_disks(group, ["disk2"], area="Exercise constraints", skills=("lvm.extend_lv",)),
            c.same_volumes(group, [volume], area="Preserving data", skills=("lvm.lv",))),
        "hints": ("Undo the layers of the old volume in the reverse order they were built.",
                  "man umount, 5 fstab, lvremove, lvextend.",
                  "umount, edit fstab, lvremove, then lvextend with -r.", "Check vgs after removing the volume."),
        "diagram": _drawn(groups, volumes),
    }


def _partition_extend(*, rng, group, volume, mount, **_):
    part = rng.choice((2, 3))
    target = 4096 + rng.choice((1, 2)) * 512 if part == 2 else 5120 + rng.choice((1, 2)) * 512
    groups = [(group, ["disk1"])]
    volumes = [_volume(group, volume, mount, 4096, "ext4")]
    size = f"{target / 1024:g} GiB"
    return {
        "title": f"Grow {mount} using only part of the spare disk",
        "scenario": f"{group}/{volume} must grow beyond what is comfortable on the {DISKS['disk1']} GiB disk "
                    f"alone. You may take {part} GiB of the {DISKS['disk2']} GiB disk; the rest is promised to "
                    "another project.",
        "requirements": (f"A GPT partition of {part} GiB on the {DISKS['disk2']} GiB disk is a physical volume "
                         f"of {group}.", f"{volume} and its file system are {size}, with the data kept.",
                         "The volume stays mounted persistently."),
        "constraints": ("Do not use the whole disk as a physical volume.",
                        "Do not recreate the group, volume or file system."),
        "learning": ("Partition a disk for LVM", "Extend a group, a volume and a file system"),
        "skills": ("storage.gpt", "lvm.vg", "lvm.extend_lv", "fs.grow"),
        "prediction": "Before you type: how much will come from each physical volume?",
        "setup": _layout(groups, volumes),
        "reference": [f"sudo parted -s {_disk('disk2')} mklabel gpt mkpart lvm 1MiB {part * 1024 + 1}MiB "
                      "set 1 lvm on", "sudo udevadm settle", f"sudo vgextend {group} {_disk('disk2')}-part1",
                      f"sudo lvextend -r -L {target}M /dev/{group}/{volume}"],
        "verify": (_size_at_least(mount, int(target * 10 / 1024)), ("data kept", KEPT.format(mount)),
                   _persistent(mount)),
        "checks": (
            c.pv_is_partition(group, "disk2", part * 1024, area="GPT partitions",
                              skills=("storage.gpt", "lvm.vg", "storage.devices")),
            c.lv_size(group, volume, target, area="Extending volumes", skills=("lvm.extend_lv",)),
            c.fs_fills(mount, group, volume, min_mib=target, area="Growing file systems", skills=("fs.grow",)),
            c.mounted(mount, "ext4", group, volume, weight=0, area="Mounting", skills=("fs.grow",)),
            _persists(mount, "ext4", group, volume, weight=0),
            _kept(mount, group, volume, ("lvm.extend_lv",)),
            c.not_recreated(mount, group, volume, area="Preserving data", skills=("lvm.extend_lv",))),
        "hints": ("Capacity is added bottom up: partition, physical volume, group, volume, file system.",
                  "man parted, vgextend, lvextend.", "parted, vgextend on the partition, lvextend -r.",
                  "vgextend runs pvcreate for you on a blank partition."),
        "diagram": _drawn(groups, volumes),
    }


def _bad_fstab(*, rng, group, volume, mount, **_):
    fs = rng.choice(("xfs", "ext4"))
    groups = [(group, ["disk1"])]
    volumes = [_volume(group, volume, mount, rng.choice((1, 2)) * 1024, fs, mounted=False, entry="wrong-fs")]
    wrong = {"xfs": "ext4", "ext4": "xfs"}[fs]
    return {
        "title": f"{mount} will not mount",
        "scenario": f"{mount} is empty. Someone edited /etc/fstab last week, and the monitoring system warns "
                    "that the next reboot may not complete.",
        "requirements": (f"{group}/{volume} is mounted on {mount} with its data.",
                         "/etc/fstab mounts it correctly at boot, and the server boots normally."),
        "constraints": ("Do not format the volume.", "Do not reboot until you have tested fstab."),
        "learning": ("Read a mount error", "Test fstab before it matters"),
        "skills": ("storage.troubleshoot", "fs.fstab"),
        "prediction": "Before you type: what does mount -a report?",
        "setup": _layout(groups, volumes),
        "reference": [f"sudo sed -i '\\# {mount} # s/ {wrong} / {fs} /' /etc/fstab",
                      "sudo systemctl daemon-reload", "sudo mount -a"],
        "verify": (_mounted(mount, fs), _persistent(mount), ("data kept", KEPT.format(mount))),
        "checks": (
            c.mounted(mount, fs, group, volume, area="Diagnosing mounts", skills=("storage.troubleshoot",)),
            c.in_fstab(mount, weight=0, area="/etc/fstab", skills=("fs.fstab",)),
            _persists(mount, fs, group, volume),
            _kept(mount, group, volume, ("storage.troubleshoot",)),
            c.same_volumes(group, [volume], area="Preserving data", skills=("storage.troubleshoot",))),
        "hints": ("Compare what the line says with what is really on the volume.",
                  "mount -a shows the error; blkid shows the file system type; man 5 fstab.",
                  "blkid, correct /etc/fstab, systemctl daemon-reload, mount -a.",
                  "Look at the third field of the fstab line."),
        "diagram": _drawn(groups, volumes),
    }


def _lost_mount(*, rng, group, volume, mount, **_):
    fs = rng.choice(("xfs", "ext4"))
    groups = [(group, ["disk1"])]
    volumes = [_volume(group, volume, mount, rng.choice((1, 2)) * 1024, fs, persist=False, mounted=False)]
    return {
        "title": f"The data on {mount} has disappeared",
        "scenario": f"After maintenance, {mount} is an empty directory and users report that their files are "
                    "gone. The maintenance notes mention deactivating storage before working on the disks.",
        "requirements": (f"The original files are available at {mount} again.",
                         "The mount survives a reboot."),
        "constraints": ("Nothing may be formatted or created: the data still exists.",),
        "learning": ("Find where data went before changing anything", "Activate a volume group"),
        "skills": ("storage.troubleshoot", "lvm.concepts", "fs.fstab"),
        "prediction": "Before you type: which layers will you inspect, from the disk upwards?",
        "setup": _layout(groups, volumes, active=False),
        "reference": [f"sudo vgchange -ay {group}", f"sudo mkdir -p {mount}",
                      _fstab_line(group, volume, mount, fs), "sudo systemctl daemon-reload", "sudo mount -a"],
        "verify": (_mounted(mount, fs), _persistent(mount), ("data kept", KEPT.format(mount))),
        "checks": (
            c.mounted(mount, fs, group, volume, area="Finding missing storage",
                      skills=("storage.troubleshoot", "lvm.concepts")),
            c.in_fstab(mount, area="/etc/fstab", skills=("fs.fstab",)),
            _persists(mount, fs, group, volume),
            _kept(mount, group, volume, ("storage.troubleshoot",)),
            c.only_disks(group, ["disk1"], area="Preserving data", skills=("storage.troubleshoot",))),
        "hints": ("Files do not vanish with an empty mount point. Where would they be?",
                  "lsblk -f, pvs, vgs, lvs -o +lv_active; man vgchange.",
                  "Activate the group, mount the volume, add the fstab line.",
                  "vgchange -ay makes the volumes of a group usable."),
        "diagram": _drawn(groups, volumes),
    }


def _swapped(*, rng, group, volume, mount, **_):
    other_volume, other_mount = _second(rng, VOLUMES, volume), _second(rng, MOUNTS, mount)
    groups = [(group, ["disk1"])]
    volumes = [_volume(group, volume, other_mount, 1024, "ext4", marker="first"),
               _volume(group, other_volume, mount, 1024, "ext4", marker="second")]
    return {
        "title": "Two services see each other's files",
        "scenario": f"Since yesterday's change, the service using {mount} sees the other service's files, and "
                    f"the reverse. {volume} belongs at {mount}; {other_volume} belongs at {other_mount}.",
        "requirements": (f"{group}/{volume} is mounted on {mount}.",
                         f"{group}/{other_volume} is mounted on {other_mount}.",
                         "Both mounts are correct after a reboot."),
        "constraints": ("Do not copy, move or delete files.",),
        "learning": ("Map mounts back to volumes", "Change existing fstab entries safely"),
        "skills": ("storage.troubleshoot", "fs.mount", "fs.fstab"),
        "prediction": "Before you type: how will you tell which file system is which?",
        "setup": _layout(groups, volumes),
        "reference": [f"sudo umount {mount} {other_mount}",
                      f"sudo sed -i '\\# {mount} #d;\\# {other_mount} #d' /etc/fstab",
                      _fstab_line(group, volume, mount, "ext4"),
                      _fstab_line(group, other_volume, other_mount, "ext4"),
                      "sudo systemctl daemon-reload", "sudo mount -a"],
        "verify": (("first in place", f"grep -q 'Belongs to: first' {mount}/important.txt"),
                   ("second in place", f"grep -q 'Belongs to: second' {other_mount}/important.txt"),
                   _persistent(mount), _persistent(other_mount)),
        "checks": tuple(
            check for name, where, marker in ((volume, mount, "first"), (other_volume, other_mount, "second"))
            for check in (
                c.mounted(where, "ext4", group, name, key=f"mounted:{where}", area="Mounting",
                          skills=("storage.troubleshoot", "fs.mount")),
                _persists_at(where, "ext4", group, name),
                c.contents(f"{where}/important.txt", _data(marker), volume=(where, group, name), weight=0,
                           area="Preserving data", skills=("storage.troubleshoot",)))
        ) + (c.same_volumes(group, [volume, other_volume], area="Preserving data",
                            skills=("storage.troubleshoot",)),),
        "hints": ("Find out what is really mounted where, and what fstab says.",
                  "findmnt, lsblk -f, blkid; man 5 fstab.", "Unmount both, correct the two lines, mount -a.",
                  "The UUIDs in fstab are on the wrong lines."),
        "diagram": _drawn(groups, volumes),
    }


def _persists_at(mount, fs, group, volume):
    return c.mounted(mount, fs, group, volume, key=f"persisted:{mount}", stage=c.REBOOT, area="/etc/fstab",
                     skills=("fs.fstab",))


def _read_only(*, rng, group, volume, mount, **_):
    fs = rng.choice(("xfs", "ext4"))
    groups = [(group, ["disk1"])]
    volumes = [_volume(group, volume, mount, rng.choice((1, 2)) * 1024, fs, entry="read-only")]
    return {
        "title": f"{mount} refuses every write",
        "scenario": f"Applications report 'Read-only file system' on {mount}. A reboot did not help.",
        "requirements": (f"{mount} is writable now.", "It is still writable after a reboot."),
        "constraints": ("Keep the data.", "Do not format the volume."),
        "learning": ("Read mount options", "Remount, and fix the cause in fstab"),
        "skills": ("storage.troubleshoot", "fs.mount", "fs.fstab"),
        "prediction": "Before you type: is the fault on the device, the file system or in configuration?",
        "setup": _layout(groups, volumes),
        "reference": [f"sudo sed -i '\\# {mount} # s/ ro / defaults /' /etc/fstab",
                      "sudo systemctl daemon-reload", f"sudo mount -o remount,rw {mount}"],
        "verify": (("writable", f"touch {mount}/probe"), _persistent(mount), ("data kept", KEPT.format(mount))),
        "checks": (
            c.mounted(mount, fs, group, volume, area="Mount options", skills=("storage.troubleshoot", "fs.mount")),
            c.fstab_options(mount, unwanted=("ro",), area="/etc/fstab", skills=("fs.fstab",)),
            _persists(mount, fs, group, volume),
            _kept(mount, group, volume, ("storage.troubleshoot",)),
            c.not_recreated(mount, group, volume, area="Preserving data", skills=("storage.troubleshoot",))),
        "hints": ("Ask the system how it is mounted before suspecting damage.",
                  "findmnt shows the options; man mount (ro, rw, remount).",
                  "Fix the fstab options, then remount.", "mount -o remount,rw changes a live mount."),
        "diagram": _drawn(groups, volumes),
    }


def _partition_swap(*, rng, group, volume, mount, **_):
    size = rng.choice((512, 768, 1024))
    part = rng.choice((2, 3))
    disk = _disk("disk2")
    groups = [(group, ["disk1"])]
    volumes = [_volume(group, volume, mount, 1024, "ext4")]
    return {
        "title": f"Divide the {DISKS['disk2']} GiB disk",
        "scenario": f"The spare {DISKS['disk2']} GiB disk is to serve two purposes: {size} MiB of extra swap, "
                    f"and {part} GiB of extra capacity for the group {group}.",
        "requirements": (f"The disk has a GPT partition table with a {size} MiB partition used as swap, active "
                         "now and after every reboot.",
                         f"A second partition of {part} GiB is a physical volume of {group}.",
                         f"{mount} keeps working."),
        "constraints": ("Leave the rest of the disk unused.", "Do not disturb the existing volume."),
        "learning": ("Create several GPT partitions", "Use one for swap and one for LVM"),
        "skills": ("storage.gpt", "swap.manage", "lvm.vg", "storage.devices"),
        "prediction": "Before you type: what will the two partitions be called?",
        "setup": _layout(groups, volumes),
        "reference": [f"sudo parted -s {disk} mklabel gpt mkpart swap linux-swap 1MiB {size + 1}MiB "
                      f"mkpart lvm {size + 1}MiB {size + 1 + part * 1024}MiB set 2 lvm on", "sudo udevadm settle",
                      f"sudo mkswap {disk}-part1", f"sudo swapon {disk}-part1",
                      f"echo \"UUID=$(sudo blkid -s UUID -o value {disk}-part1) none swap defaults 0 0\" | "
                      "sudo tee -a /etc/fstab", "sudo systemctl daemon-reload",
                      f"sudo vgextend {group} {disk}-part2"],
        "verify": (("swap is active", "test -n \"$(swapon --show=NAME --noheadings)\""),
                   ("the group gained a physical volume",
                    f"test \"$(vgs --noheadings -o pv_count {group} | tr -d ' ')\" = 2"), _persistent(mount)),
        "checks": (
            c.swap_partition("disk2", size, area="Swap on a partition", skills=("swap.manage", "storage.gpt")),
            c.swap_partition_fstab("disk2", size, area="/etc/fstab", skills=("swap.manage",)),
            c.swap_partition("disk2", size, key="swap-persisted", stage=c.REBOOT, area="/etc/fstab",
                             skills=("swap.manage",), follows=("swap-on", "swap-fstab")),
            c.pv_is_partition(group, "disk2", part * 1024, area="GPT partitions",
                              skills=("storage.gpt", "lvm.vg", "storage.devices")),
            c.mounted(mount, "ext4", group, volume, weight=0, area="Mounting", skills=("lvm.vg",)),
            _kept(mount, group, volume, ("lvm.vg",)),
            c.same_volumes(group, [volume], area="Preserving data", skills=("lvm.vg",))),
        "hints": ("One partition table, two partitions, two quite different uses.",
                  "man parted (mkpart), mkswap, swapon, vgextend.",
                  "parted, mkswap and swapon on the first, fstab, vgextend with the second.",
                  "Swap in fstab: UUID=...  none  swap  defaults  0 0"),
        "diagram": _drawn(groups, volumes),
    }


def _swap_lost(*, rng, group, volume, mount, **_):
    size = rng.choice((512, 768))
    name = "lvswap"
    groups = [(group, ["disk2"])]
    return {
        "title": "The server has lost its swap",
        "scenario": "Monitoring shows no swap on this server. The change log says swap was added on a logical "
                    "volume last month and worked until the next reboot.",
        "requirements": (f"The existing swap volume in {group} is in use now.", "It is activated at every boot."),
        "constraints": ("Do not create a new volume or a new swap signature.",),
        "learning": ("Find what already exists before creating anything", "Persist swap"),
        "skills": ("swap.manage", "storage.troubleshoot"),
        "prediction": "Before you type: how will you find a volume that holds a swap signature?",
        "setup": {"volumes": {"groups": [{"name": group, "disks": ["disk2"]}], "volumes": []},
                  "swaps": [{"group": group, "name": name, "size_mib": size}]},
        "reference": [f"sudo swapon /dev/{group}/{name}",
                      f"echo '/dev/{group}/{name} none swap defaults 0 0' | sudo tee -a /etc/fstab",
                      "sudo systemctl daemon-reload"],
        "verify": (("swap is active", "test -n \"$(swapon --show=NAME --noheadings)\""),
                   ("fstab activates it", f"swapoff /dev/{group}/{name} && swapon -a && "
                                          "test -n \"$(swapon --show=NAME --noheadings)\"")),
        "checks": (
            c.swap_active(group, name, area="Finding existing swap",
                          skills=("swap.manage", "storage.troubleshoot")),
            c.swap_in_fstab(group, name, area="/etc/fstab", skills=("swap.manage",)),
            c.swap_active(group, name, key="swap-persisted", stage=c.REBOOT, area="/etc/fstab",
                          skills=("swap.manage", "storage.troubleshoot"), follows=("swap-on", "swap-fstab")),
            c.same_volumes(group, [name], area="Preserving data", skills=("swap.manage",))),
        "hints": ("Nothing needs to be built. Something that exists is not being used.",
                  "lsblk -f shows signatures; man swapon, man 5 fstab.", "swapon, then add the fstab line.",
                  "DEVICE none swap defaults 0 0"),
        "diagram": _drawn(groups, []),
    }
