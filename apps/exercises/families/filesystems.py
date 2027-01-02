"""VFAT, labels, mount options and swap files."""

import random

from .. import checks as c
from .accounts import survives
from .base import Exercise, Prompt, complete_solution, early

KEY = "filesystems"
TITLE = "File systems and swap files"
SCENARIOS = {
    1: ("vfat-share", "labelled-xfs", "no-exec", "new-swapfile", "ext4-mount"),
    2: ("vfat-label", "relabel", "options-fix", "swapfile-boot", "vfat-options"),
    3: ("vfat-repair", "lost-label", "harden", "bigger-swap", "label-keep-data"),
}
DISK = "/dev/disk/by-id/virtio-disk1"
SITES = ("billing", "intranet", "warehouse", "reporting", "staging", "archive", "monitoring", "print")

CONCEPT = """A file system is made on a device with mkfs and attached with mount. /etc/fstab lists what is mounted at
boot, naming the device by UUID or LABEL so that it does not depend on the order disks are found. Options such as
noexec and nodev restrict what the mounted files can do. Swap may be a partition, a volume or a file."""

EXAMPLE = """Task: make an ext4 file system labelled LOGS on an empty disk and mount it at /mnt/logs at boot.

1. sudo mkfs.ext4 -L LOGS /dev/disk/by-id/virtio-disk2
2. sudo mkdir -p /mnt/logs
3. echo 'LABEL=LOGS /mnt/logs ext4 defaults 0 0' | sudo tee -a /etc/fstab
4. sudo systemctl daemon-reload && sudo mount -a && findmnt /mnt/logs"""

PROMPTS = (
    Prompt("label", "Why mount by LABEL or UUID rather than /dev/vdb?",
           "Device names can change between boots; labels and UUIDs belong to the file system.",
           ("I said names can change",)),  # fmt: skip
    Prompt("verify", "How do you test an fstab line without rebooting?",
           "Unmount, then run mount -a and findmnt; findmnt --verify checks the syntax.",
           ("I mentioned mount -a or findmnt --verify",)),  # fmt: skip
    Prompt("noexec", "What does noexec stop, and what does it not stop?",
           "Running programs directly from that file system; an interpreter can still read a script there.",
           ("I mentioned direct execution",)),  # fmt: skip
)

PREDICTIONS = {
    1: "Before you type: what will findmnt show when you are done?",
    2: "Before you type: what is mounted now, and what does /etc/fstab say?",
    3: "Before you type: which data must survive, and how will you know it did?",
}


def generate(level: int, scenario: str, seed: int) -> Exercise:
    rng = random.Random(f"{KEY}/{level}/{scenario}/{seed}")
    parts = _BUILD[scenario](rng)
    site = rng.choice(SITES)
    parts["title"] = f"{parts['title']} ({site})"
    parts["scenario"] = f"On the {site} server: {parts['scenario']}"
    reference = parts.pop("reference")
    hints = (*parts.pop("hints"), complete_solution(reference))
    return Exercise(
        family=KEY, level=level, scenario_key=scenario, seed=seed, reference=tuple(reference), hints=hints,
        difficulty={1: "Foundation", 2: "Intermediate", 3: "Challenging"}[level], minutes={1: 10, 2: 14, 3: 20}[level],
        wrong=parts.pop("wrong", None) or early(reference), prediction=PREDICTIONS[level], concept=CONCEPT,
        prompts=PROMPTS, template="storage", example=EXAMPLE,
        manuals=("fstab(5)", "mount(8)", "mkfs.vfat(8)", "xfs_admin(8)", "e2label(8)", "mkswap(8)", "swapon(8)"),
        requires=("mkfs.vfat", "mkfs.xfs", "findmnt", "swapon"), packages=("dosfstools", "xfsprogs", "util-linux"),
        diagram={}, **parts,
    )  # fmt: skip


def _task(title, scenario, requirements, skills, steps, reference, checks, hints, **extra):
    return {
        "title": title,
        "scenario": scenario,
        "requirements": tuple(requirements),
        "constraints": tuple(extra.pop("constraints", ("Do not touch the system disk.",))),
        "learning": (title,),
        "skills": tuple(skills),
        "setup": {"steps": [list(s) for s in steps]},
        "reference": list(reference),
        "checks": tuple(checks),
        "hints": tuple(hints),
        "verify": extra.pop("verify", (("fstab parses", "findmnt --verify >/dev/null 2>&1 || true"),)),
        **extra,
    }


# --- checks ------------------------------------------------------------------


def _mounted(point, fs, skills, options=(), key="mounted"):
    want = f" with {', '.join(options)}" if options else ""

    def judge(lines):
        rows = [x.split(" ") for x in lines]
        return any(r[0] == point and r[1] == fs and set(options) <= set(r[-1].split(",")) for r in rows)

    return c.query("mounts", "", f"{point} is a mounted {fs} file system{want}", f"{fs} on {point}{want}", judge,
                   key=f"{key}:{point}", area="Mounted now", skills=skills, concept="mounting",
                   explanation="findmnt shows what is mounted and with which options.")  # fmt: skip


def _listed(point, fs, skills, source="", options=(), key="fstab"):
    """An fstab line for `point`. `source` is a prefix such as LABEL=NAME or UUID=."""

    def judge(lines):
        for line in lines:
            fields = line.split(" ")
            if len(fields) >= 4 and fields[1] == point:
                return (fields[2] == fs and fields[0].startswith(source or ("UUID=", "LABEL="))
                        and set(options) <= set(fields[3].split(",")))  # fmt: skip
        return False

    by = source or "UUID or LABEL"
    return c.query("fstab", "", f"/etc/fstab mounts {point} ({fs}) by {by}" + (f" with {','.join(options)}" if options else ""),  # noqa: E501
                   f"{by} {point} {fs}", judge, key=f"{key}:{point}", area="Persistent configuration", skills=skills,
                   concept="fstab", explanation="Without an fstab line the mount is gone after a reboot.")  # fmt: skip


def _label(disk, fs, label, skills):
    want = f"{disk} {fs} {label}"
    return c.query("filesystems", "", f"{disk} holds a {fs} file system labelled {label}", want,
                   lambda v: want in v, key=f"label:{disk}", area="File system", skills=skills, concept="labels",
                   explanation="mkfs sets a label; xfs_admin, e2label or fatlabel change it.")  # fmt: skip


def _data(point, skills):
    return c.text_contains(f"{point}/important.txt", "keep me", "the original data", key="data", area="Data",
                           skills=skills, weight=0)  # fmt: skip


def _swap(path, mib, skills, key="swap"):
    return c.query("swaps", "", f"{path} is active swap of {mib} MiB", f"{path} {mib}",
                   lambda v: any(x.split(" ")[0] == path and abs(int(x.split(" ")[1]) - mib) <= 2 for x in v),
                   key=key, area="Active swap", skills=skills, concept="swap",
                   explanation="mkswap prepares, swapon activates.")  # fmt: skip


def _swap_listed(path, skills):
    return c.query("fstab", "", f"{path} is activated at boot through /etc/fstab", f"{path} none swap",
                   lambda v: any(x.split(" ")[0] == path and x.split(" ")[2] == "swap" for x in v), key="swap-fstab",
                   area="Persistent configuration", skills=skills, concept="fstab",
                   explanation="A line 'PATH none swap defaults 0 0'.")  # fmt: skip


def _persist(source, point, fs, options="defaults"):
    return (f"sudo mkdir -p {point}", f"echo '{source} {point} {fs} {options} 0 0' | sudo tee -a /etc/fstab",
            "sudo systemctl daemon-reload", f"sudo mount {point}")  # fmt: skip


def _volume(title, scenario, fs, label, point, skills, options=(), requirements=(), mkfs=None, hints=()):
    flag = "-n" if fs == "vfat" else "-L"
    mounted, listed = _mounted(point, fs, skills, options), _listed(point, fs, skills, f"LABEL={label}", options)
    made = _label("disk1", fs, label, skills)
    return _task(
        title, scenario,
        requirements or (f"Make a {fs} file system labelled {label} on {DISK}.",
                         f"Mount it at {point} now and at boot, by label.",
                         *([f"Use the mount option{'s' if len(options) > 1 else ''} {','.join(options)}."]
                           if options else [])),
        skills, [], (mkfs or f"sudo mkfs.{fs} {flag} {label} {DISK}",
                     *_persist(f"LABEL={label}", point, fs, ",".join(options) or "defaults")),
        (made, mounted, listed, survives(mounted)),
        hints or ("Make, mount, then make it permanent.", f"man mkfs.{fs}.", "fstab: source, point, type, options.",
                  f"LABEL={label} {point} {fs}"),
    )  # fmt: skip


def _vfat_share(rng):
    label, point = rng.choice(("SHARE", "USBDATA", "TRANSFER", "EXCHANGE", "CAMERA")), "/mnt/share"
    return _volume("A VFAT file system", "Files must be exchanged with systems that read only VFAT.", "vfat", label,
                   point, ("fs.vfat", "fs.mount", "fs.labels"))  # fmt: skip


def _labelled_xfs(rng):
    label = rng.choice(("PROJECTS", "RESULTS", "IMAGES", "BACKUPS", "SCRATCH"))
    return _volume("Mount by label", "A new XFS file system is needed, identified by a label.", "xfs", label,
                   f"/mnt/{label.lower()}", ("fs.labels", "fs.mount"))  # fmt: skip


def _ext4_mount(rng):
    label = rng.choice(("MEDIA", "QUEUE", "SPOOL", "CACHE", "DROPBOX"))
    return _volume("An ext4 file system", "An application requires ext4.", "ext4", label, f"/mnt/{label.lower()}",
                   ("fs.labels", "fs.mount"))  # fmt: skip


def _no_exec(rng):
    label = rng.choice(("UPLOADS", "INBOX", "DEPOSIT", "INTAKE", "DROPZONE"))
    return _volume("No programs from uploads", "Users upload files here; nothing there may be executed.", "ext4", label,
                   f"/mnt/{label.lower()}", ("fs.options", "fs.mount"), options=("noexec",))  # fmt: skip


def _vfat_label(rng):
    label, point = rng.choice(("BOOTKIT", "FIRMWARE", "TOOLS", "INSTALL", "RESCUE")), "/mnt/kit"
    check = _label("disk1", "vfat", label, ("fs.vfat", "fs.labels"))
    mounted = _mounted(point, "vfat", ("fs.vfat",))
    listed = _listed(point, "vfat", ("fs.vfat", "fs.labels"), f"LABEL={label}")
    return _task("Label and mount an existing VFAT disk", "disk1 already holds a VFAT file system with another label.",
                 (f"Change its label to {label} without reformatting.", f"Mount it at {point} by label, now and at boot."),  # noqa: E501
                 ("fs.vfat", "fs.labels"), [("mkfs", "disk1", "vfat", "OLDNAME")],
                 (f"sudo fatlabel {DISK} {label}", *_persist(f"LABEL={label}", point, "vfat")),
                 (check, mounted, listed, survives(mounted)),
                 ("Labels can be changed in place.", "man fatlabel.", "Then fstab.", "fatlabel DEVICE NAME"))  # fmt: skip  # noqa: E501


def _vfat_options(rng):
    point = f"/mnt/{rng.choice(('exports', 'handover', 'pickup', 'outbox', 'courier'))}"
    mounted = _mounted(point, "vfat", ("fs.vfat", "fs.options"), ("ro",))
    listed = _listed(point, "vfat", ("fs.vfat", "fs.options"), "LABEL=HANDOUT", ("ro",))
    return _task("Read-only exchange disk", "A VFAT disk labelled HANDOUT must be readable and never writable.",
                 (f"Mount it read-only at {point}, now and at boot, by label.",), ("fs.vfat", "fs.options"),
                 [("mkfs", "disk1", "vfat", "HANDOUT")], _persist("LABEL=HANDOUT", point, "vfat", "ro"),
                 (mounted, listed, survives(mounted)),
                 ("The option is in the fourth field.", "man mount: ro.", "Mount by label.", "LABEL=HANDOUT ... vfat ro"))  # fmt: skip  # noqa: E501


def _relabel(rng):
    old, new = rng.sample(("ALPHA", "BRAVO", "DELTA", "KILO", "OMEGA", "SIERRA"), 2)
    point = "/mnt/team"
    made = _label("disk1", "ext4", new, ("fs.labels",))
    listed = _listed(point, "ext4", ("fs.labels", "fs.fstab"), f"LABEL={new}")
    mounted = _mounted(point, "ext4", ("fs.labels",))
    return _task("Rename a label", f"The file system at {point} is labelled {old} and must be called {new}.",
                 (f"Change the label to {new}.", "Keep it mounted and mounted at boot, by the new label."),
                 ("fs.labels", "fs.fstab"),
                 [("mkfs", "disk1", "ext4", old), ("fstab", f"LABEL={old}", point, "ext4", "defaults"), ("mount", point),  # noqa: E501
                  ("keep", point)],
                 (f"sudo e2label {DISK} {new}", f"sudo sed -i 's/LABEL={old}/LABEL={new}/' /etc/fstab",
                  "sudo systemctl daemon-reload"),
                 (made, listed, c.guard(mounted), _data(point, ("fs.labels",)), survives(mounted)),
                 ("fstab refers to the label.", "man e2label.", "Update fstab as well.", "e2label ; edit fstab"),
                 wrong=(("fstab left with the old label", (f"sudo e2label {DISK} {new}",), ("fstab:",)),))  # fmt: skip  # noqa: E501


def _options_fix(rng):
    label = rng.choice(("LEDGER", "ORDERS", "STOCK", "AUDIT", "CLAIMS"))
    point = f"/mnt/{label.lower()}"
    skills = ("fs.options", "fs.fstab")
    mounted = _mounted(point, "ext4", skills, ("rw", "noatime"))
    listed = _listed(point, "ext4", skills, f"LABEL={label}", ("noatime",))
    return _task("Wrong mount options", f"The application cannot write to {point}.",
                 (f"{point} is writable and mounted with noatime, now and at boot.",), skills,
                 [("mkfs", "disk1", "ext4", label), ("fstab", f"LABEL={label}", point, "ext4", "ro"), ("mount", point)],
                 (f"sudo sed -i '/{label}/s/ ro / noatime /' /etc/fstab", "sudo systemctl daemon-reload",
                  f"sudo mount -o remount,rw,noatime {point}"),
                 (mounted, listed, survives(mounted)),
                 ("Read the current options.", "findmnt shows them.", "Change fstab and remount.",
                  "mount -o remount,rw,noatime"))  # fmt: skip


def _harden(rng):
    label = rng.choice(("PUBLIC", "ANON", "GUEST", "KIOSK", "SANDBOX"))
    point = f"/mnt/{label.lower()}"
    options = ("noexec", "nosuid", "nodev")
    mounted = _mounted(point, "xfs", ("fs.options",), options)
    listed = _listed(point, "xfs", ("fs.options", "fs.fstab"), f"LABEL={label}", options)
    return _task("Harden a mount", f"{point} is writable by untrusted users.",
                 ("Mount it with noexec,nosuid,nodev, now and at boot.", "Keep the data."), ("fs.options", "fs.fstab"),
                 [("mkfs", "disk1", "xfs", label), ("fstab", f"LABEL={label}", point, "xfs", "defaults"),
                  ("mount", point), ("keep", point)],
                 (f"sudo sed -i '/{label}/s/defaults/noexec,nosuid,nodev/' /etc/fstab", "sudo systemctl daemon-reload",
                  f"sudo mount -o remount,noexec,nosuid,nodev {point}"),
                 (mounted, listed, _data(point, ("fs.options",)), survives(mounted)),
                 ("Three options are needed.", "man mount.", "fstab and the running mount.", "remount,noexec,nosuid,nodev"))  # fmt: skip  # noqa: E501


def _vfat_repair(rng):
    point = f"/mnt/{rng.choice(('ship', 'dock', 'depot', 'yard', 'bay'))}"
    mounted = _mounted(point, "vfat", ("fs.vfat",))
    listed = _listed(point, "vfat", ("fs.vfat", "fs.fstab"), "LABEL=DOCKET")
    return _task("The entry does not mount", f"{point} should hold the VFAT disk labelled DOCKET, but mounting fails.",
                 (f"Correct the configuration so it is mounted at {point}, now and at boot.",),
                 ("fs.vfat", "fs.fstab"),
                 [("mkfs", "disk1", "vfat", "DOCKET"), ("fstab", "LABEL=DOCKET", point, "ext4", "defaults,nofail")],
                 ("sudo sed -i '/DOCKET/s/ ext4 / vfat /' /etc/fstab", "sudo systemctl daemon-reload",
                  f"sudo mount {point}"),
                 (mounted, listed, survives(mounted)),
                 ("Try to mount it and read the error.", "lsblk -f shows the real type.", "fstab names another type.",
                  "ext4 should be vfat"))  # fmt: skip


def _lost_label(rng):
    label = rng.choice(("REPORTS", "EXPORTS", "SOURCES", "TARGETS", "PAYROLL"))
    point = f"/mnt/{label.lower()}"
    mounted = _mounted(point, "xfs", ("fs.labels",))
    listed = _listed(point, "xfs", ("fs.labels", "fs.fstab"), f"LABEL={label}")
    return _task("Nothing is mounted", f"{point} is empty after maintenance.",
                 (f"Mount the XFS file system on disk1 at {point}, now and at boot, by a label.", "Keep the data."),
                 ("fs.labels", "fs.fstab"),
                 [("mkfs", "disk1", "xfs", label), ("fstab", f"LABEL=OLD{label[:6]}", point, "xfs", "defaults,nofail")],
                 (f"sudo sed -i 's/LABEL=OLD{label[:6]} /LABEL={label} /' /etc/fstab", "sudo systemctl daemon-reload",
                  f"sudo mount {point}"),
                 (mounted, listed, survives(mounted)),
                 ("Compare fstab with the disks.", "lsblk -f or blkid.", "The label in fstab does not exist.",
                  "fix LABEL= then mount"))  # fmt: skip


def _label_keep(rng):
    label = rng.choice(("HISTORY", "LEGACY", "RECORDS", "MINUTES", "INVOICES"))
    point = f"/mnt/{label.lower()}"
    made = _label("disk1", "xfs", label, ("fs.labels",))
    mounted = _mounted(point, "xfs", ("fs.labels",))
    listed = _listed(point, "xfs", ("fs.labels", "fs.fstab"), f"LABEL={label}")
    return _task("Label a disk that has data", f"disk1 is mounted at {point} by device path and holds data.",
                 (f"Label the file system {label} and mount it at {point} by that label.", "The data must survive."),
                 ("fs.labels", "fs.fstab"),
                 [("mkfs", "disk1", "xfs", "NONE"), ("fstab", DISK, point, "xfs", "defaults"), ("mount", point),
                  ("keep", point)],
                 (f"sudo umount {point}", f"sudo xfs_admin -L {label} {DISK}",
                  f"sudo sed -i 's#{DISK}#LABEL={label}#' /etc/fstab", "sudo systemctl daemon-reload",
                  f"sudo mount {point}"),
                 (made, c.guard(mounted), listed, _data(point, ("fs.labels",)), survives(mounted)),
                 ("Do not make a new file system.", "man xfs_admin.", "XFS must be unmounted to relabel.",
                  "umount ; xfs_admin -L ; fstab ; mount"))  # fmt: skip


def _swap_task(title, scenario, path, mib, steps, reference, skills=("swap.file",), hints=()):
    active, listed = _swap(path, mib, skills), _swap_listed(path, skills)
    return _task(title, scenario, (f"{path} is a {mib} MiB swap file, active now and at boot.",), skills, steps,
                 reference, (active, listed, survives(active)),
                 hints or ("A swap file must be complete and private.", "man mkswap, swapon.", "Mode 0600, then fstab.",
                           "dd ; chmod 600 ; mkswap ; swapon ; fstab"))  # fmt: skip


def _make_swap(path, mib):
    return (f"sudo dd if=/dev/zero of={path} bs=1M count={mib} status=none", f"sudo chmod 600 {path}",
            f"sudo mkswap {path}", f"sudo swapon {path}",
            f"echo '{path} none swap defaults 0 0' | sudo tee -a /etc/fstab")  # fmt: skip


def _new_swapfile(rng):
    mib = rng.choice((128, 192, 256, 320, 384))
    path = "/var/lab/swapfile"
    return _swap_task("Add a swap file", "More swap is needed and no disk is free.", path, mib,
                      [], ("sudo mkdir -p /var/lab", *_make_swap(path, mib)))  # fmt: skip


def _swapfile_boot(rng):
    mib = rng.choice((128, 192, 256, 320, 384))
    path = "/srv/swap.img"
    return _swap_task("A swap file that is not used", f"{path} was created but is neither active nor listed.", path, mib,  # noqa: E501
                      [("swapfile", path, str(mib), "made")],
                      (f"sudo swapon {path}", f"echo '{path} none swap defaults 0 0' | sudo tee -a /etc/fstab"))  # fmt: skip  # noqa: E501


def _bigger_swap(rng):
    old, new = rng.choice(((64, 256), (96, 320), (128, 384), (64, 192), (96, 256)))
    path = "/srv/swap.img"
    return _swap_task("Enlarge a swap file", f"{path} is {old} MiB and must be {new} MiB.", path, new,
                      [("swapfile", path, str(old), "active")],
                      (f"sudo swapoff {path}", *_make_swap(path, new)))  # fmt: skip


_BUILD = {
    "vfat-share": _vfat_share, "labelled-xfs": _labelled_xfs, "no-exec": _no_exec, "new-swapfile": _new_swapfile,
    "ext4-mount": _ext4_mount, "vfat-label": _vfat_label, "relabel": _relabel, "options-fix": _options_fix,
    "swapfile-boot": _swapfile_boot, "vfat-options": _vfat_options, "vfat-repair": _vfat_repair,
    "lost-label": _lost_label, "harden": _harden, "bigger-swap": _bigger_swap, "label-keep-data": _label_keep,
}  # fmt: skip
