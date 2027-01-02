"""Short questions to answer from memory. The learner judges their own answer, so nothing
here is graded evidence: it moves no skill state and no review interval."""
from django.utils import timezone

from .models import RecallLog

MINUTES = 3
KINDS = {"command": "Command recall", "predict": "Predict the configuration",
         "troubleshoot": "Troubleshooting recall", "concept": "Explain the concept"}

# key, kind, skills, question, model answer
CARDS = (
    ("cmd-chmod-sym", "command", ("perms.change",),
     "Give the group write permission on report.txt without touching anything else.", "chmod g+w report.txt"),
    ("cmd-setgid", "command", ("perms.directory",),
     "Make files created in /srv/team inherit the directory's group.", "chmod g+s /srv/team"),
    ("cmd-append-group", "command", ("users.ids",),
     "Add alice to the group ops and keep her other groups.", "usermod -aG ops alice (or gpasswd -a alice ops)"),
    ("cmd-chown-tree", "command", ("perms.change", "files.manage"),
     "Change owner to pat and group to web for /srv/site and everything in it.", "chown -R pat:web /srv/site"),
    ("cmd-namei", "command", ("perms.diagnose",),
     "Show the owner and mode of every component of /srv/a/b/file.", "namei -l /srv/a/b/file"),
    ("cmd-lvextend", "command", ("lvm.extend_lv", "fs.grow"),
     "Add 2 GiB to vg/data and grow its file system in one command.", "lvextend -r -L +2G /dev/vg/data"),
    ("cmd-vgcreate", "command", ("lvm.vg",),
     "Create the volume group vg1 on /dev/vdb with 16 MiB extents.", "vgcreate -s 16M vg1 /dev/vdb"),
    ("cmd-extents", "command", ("lvm.lv",), "Create a volume of exactly 200 extents named db in vg1.",
     "lvcreate -n db -l 200 vg1"),
    ("cmd-blkid", "command", ("fs.fstab",), "Which command prints a file system's UUID and type?",
     "blkid DEVICE (or lsblk -f)"),
    ("cmd-pvmove", "command", ("lvm.pv",), "Move all data off /dev/vdb and take it out of vg1.",
     "pvmove /dev/vdb; vgreduce vg1 /dev/vdb; pvremove /dev/vdb"),
    ("cmd-swap", "command", ("swap.manage",), "Turn the volume vg/swap into swap and start using it.",
     "mkswap /dev/vg/swap; swapon /dev/vg/swap"),
    ("pre-class", "predict", ("perms.read",),
     "A file is mode 0460 and owned by you. Your group owns it too. Can you write to it?",
     "No. As owner only the owner bits apply (r--). The group's rw- is not added."),
    ("pre-dir-r", "predict", ("perms.directory",),
     "A directory is r-- for you. What does ls -l inside it show, and can you cat a file there?",
     "Names may be listed but their details cannot be read, and files cannot be opened: both need x."),
    ("pre-lvextend", "predict", ("fs.grow",),
     "You run lvextend -L 4G on a 2 GiB XFS volume. What does df report?",
     "Still about 2 GiB: the file system was not grown."),
    ("pre-fstab", "predict", ("fs.fstab", "fs.mount"),
     "You mount a volume by hand and reboot. What is at the mount point?",
     "The empty directory: nothing mounts it without an fstab entry (or unit)."),
    ("pre-usermod", "predict", ("users.ids",), "bob is in wheel and dev. After usermod -G ops bob, which "
     "supplementary groups remain?", "Only ops. -G without -a replaces the list."),
    ("ts-boot", "troubleshoot", ("fs.fstab", "storage.troubleshoot"),
     "A server stops in emergency mode after you edited fstab. What do you do?",
     "Log in on the console as root, run journalctl -xb to find the failed unit, correct or remove the "
     "line, systemctl daemon-reload, mount -a, reboot."),
    ("ts-nospace", "troubleshoot", ("storage.troubleshoot",),
     "Users report 'No space left' although lvs shows a large volume. What do you compare?",
     "df -h against lvs: if the file system is smaller than the volume, grow it. Also df -i for inodes."),
    ("ts-denied", "troubleshoot", ("perms.diagnose",),
     "A user gets 'Permission denied' on a file whose mode allows them. What next?",
     "id for their groups, namei -l for every parent directory, getfacl for ACL entries and the mask, then "
     "SELinux (ls -Z, ausearch)."),
    ("ts-missing-lv", "troubleshoot", ("lvm.concepts",),
     "/dev/vg/data does not exist but the disk is present. Where do you look?",
     "pvs, vgs, lvs -o +lv_active; the group may be inactive: vgchange -ay vg."),
    ("con-extent", "concept", ("lvm.concepts",), "What is a physical extent and why does it matter?",
     "The fixed-size unit a volume group allocates. Volume sizes are rounded to whole extents."),
    ("con-gpt", "concept", ("storage.gpt", "storage.devices"),
     "Why identify a disk by size and serial before partitioning it?",
     "Device names can change between boots; writing to the wrong one destroys data."),
    ("con-mask", "concept", ("perms.directory",), "What does the ACL mask limit?",
     "The effective rights of named users, named groups and the owning group; not the owner or other."),
    ("con-fs", "concept", ("fs.create", "fs.grow"), "Can XFS shrink? What grows it?",
     "No. xfs_growfs on the mount point; ext4 uses resize2fs and can shrink offline."),
)


def deck(user) -> tuple:
    """The fixed questions, and those of every lesson the learner has opened: nobody is asked about
    something the course has not introduced to them yet."""
    from apps.academy import content  # the course refers to exercises, so it is loaded late
    from apps.academy.models import LessonProgress

    opened = set(LessonProgress.objects.filter(user=user).values_list("lesson", flat=True))
    return CARDS + tuple(c for c in content.recall_cards() if c[0].rpartition(":")[0] in opened)


def known(key) -> bool:
    from apps.academy import content

    return any(key == card[0] for card in (*CARDS, *content.recall_cards()))


def pick(user, skills=(), limit=5) -> list[dict]:
    """Mixed topics: due skills first, then what was answered longest ago or never."""
    seen: dict = {}
    for key, rating, when in RecallLog.objects.filter(user=user).order_by("at").values_list("key", "rating", "at"):
        seen[key] = (rating, when)
    now = timezone.now()

    def rank(card):
        key, _, card_skills, *_ = card
        rating, when = seen.get(key, (0, None))
        recently = when is not None and (now - when).days < (1 if rating < 3 else 7)
        return (recently, not set(card_skills) & set(skills), when.timestamp() if when else 0, key)

    waiting = sorted((card for card in deck(user) if not rank(card)[0]), key=rank)
    # Take the kinds in turn, so that a short list is still mixed practice.
    turn: dict = {}
    order = {}
    for position, card in enumerate(waiting):
        turn[card[1]] = turn.get(card[1], 0) + 1
        order[card[0]] = (rank(card)[1], turn[card[1]], position)
    return [{"key": k, "kind": KINDS[kind], "skills": s, "question": q, "answer": a}
            for k, kind, s, q, a in sorted(waiting, key=lambda card: order[card[0]])][:limit]
