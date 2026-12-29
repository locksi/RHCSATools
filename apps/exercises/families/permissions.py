"""File permissions: configure, choose from constraints, and diagnose."""
import hashlib
import random

from .. import checks as c
from .base import Exercise, Prompt, complete_solution

KEY = "permissions"
TITLE = "File permissions"
SCENARIOS = {1: ("build", "tighten"), 2: ("team-file", "drop-box"), 3: ("blocked-parent", "missing-member")}
USERS = ["alice", "brian", "carla", "devon", "elena", "farid", "grace", "hector", "imani", "jonas"]
GROUPS = ["analytics", "finance", "ops", "research", "design", "support", "audit", "platform"]
DIRS = ["reports", "budget", "releases", "intake", "handover", "rota", "quotes"]
FILES = ["summary.txt", "forecast.csv", "notes.md", "ledger.txt", "runbook.md", "schedule.txt"]

CONCEPT = """The kernel checks one class only. If the process's user owns the object, the owner bits apply and
nothing else. Otherwise, if any of its groups matches the object's group, the group bits apply. Otherwise
the other bits.

On a file: r reads, w changes, x runs. On a directory: r lists names, w creates, renames and deletes
entries (with x), x lets you pass through to reach what is inside.

To reach /a/b/file you need x on /, /a and /b before the file's own bits are even considered.
Root bypasses these checks, so test as the real user."""

EXAMPLE = """Task: pat owns /srv/demo/plan.txt; group crew may read it; nobody else may.

1. Sort people into classes: pat is the user class, crew members the group class, the rest 'other'.
2. Write the bits per class: rw- r-- ---  which is 6 4 0.
3. The directory needs search (x) for both classes that must reach the file: rwx r-x ---  = 750.
4. chown pat:crew /srv/demo /srv/demo/plan.txt; chmod 750 /srv/demo; chmod 640 /srv/demo/plan.txt
5. Check as a real user, both what must work and what must fail: sudo -u pat cat /srv/demo/plan.txt"""

PROMPTS = (
    Prompt("reach", "Why can a user have read permission on a file and still be unable to read it?",
           "Every directory on the path needs search (x) permission for that user. A missing x anywhere "
           "above the file stops the lookup before the file's mode is consulted.",
           ("I said every parent directory is checked", "I named the execute/search bit",
            "I did not rely on the file's own mode alone")),
    Prompt("class", "A user owns a file with mode 0047. Can they read it? Why?",
           "No. The owner class is chosen because they own it, and it has no permissions. The kernel does "
           "not fall through to group or other.",
           ("I said no", "I explained that only one class is evaluated", "I did not add permissions together")),
    Prompt("verify", "How would you prove your solution works without logging in as each user?",
           "Run a command as that user, for example sudo -u NAME cat FILE and attempts that must fail, "
           "and inspect each path component with namei -l or stat.",
           ("I tested as the real user, not root", "I tested what must fail as well as what must work",
            "I checked the whole path")),
)

SKILLS = {1: ("files.manage", "perms.read", "perms.change"),
          2: ("perms.change", "perms.directory", "users.ids"),
          3: ("perms.diagnose", "perms.directory")}
PREDICTIONS = {
    1: "Before you type: which three permission classes will you set, and who falls into each?",
    2: "Before you type: for each user, which class will apply to them?",
    3: "Before you type: list every object the kernel checks on the way to the file.",
}


def _symbolic(mode: int) -> str:
    """0o750 -> u=rwx,g=rx,o="""
    parts = []
    for letter, shift in (("u", 6), ("g", 3), ("o", 0)):
        bits = (mode >> shift) & 7
        parts.append(f"{letter}=" + "".join(c for c, b in (("r", 4), ("w", 2), ("x", 1)) if bits & b))
    return ",".join(parts)


def _stat(path, owner, group, mode):
    return (f"{path} is {owner}:{group} {mode:o}",
            f"test \"$(stat -c '%U %G %a' {path})\" = '{owner} {group} {mode:o}'")


def _can(user, flag, path, yes=True):
    negate = "" if yes else "! "
    words = {"-r": "read", "-w": "write", "-x": "enter"}
    return (f"{user} {'can' if yes else 'cannot'} {words[flag]} {path}",
            f"{negate}runuser -u {user} -- test {flag} {path}")


def _digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def generate(level: int, scenario: str, seed: int) -> Exercise:
    rng = random.Random(f"{KEY}/{level}/{scenario}/{seed}")
    first, second, third = rng.sample(USERS, 3)
    group, other_group = rng.sample(GROUPS, 2)
    area, file_name = rng.choice(DIRS), rng.choice(FILES)
    directory = f"/srv/{area}-{group}"
    path = f"{directory}/{file_name}"
    build = {(1, "build"): _build, (1, "tighten"): _tighten, (2, "team-file"): _team_file,
             (2, "drop-box"): _drop_box, (3, "blocked-parent"): _blocked_parent,
             (3, "missing-member"): _missing_member}[(level, scenario)]
    parts = build(rng=rng, users=(first, second, third), group=group, other_group=other_group,
                  directory=directory, path=path, file_name=file_name)
    reference = parts.pop("reference")
    hints = (*parts.pop("hints"), complete_solution(reference))
    return Exercise(
        family=KEY, level=level, scenario_key=scenario, seed=seed, reference=tuple(reference), hints=hints,
        difficulty={1: "Foundation", 2: "Intermediate", 3: "Challenging"}[level], skills=SKILLS[level],
        prediction=PREDICTIONS[level], concept=CONCEPT, prompts=PROMPTS, template="single", example=EXAMPLE,
        manuals=("chmod(1)", "chown(1)", "stat(1)", "namei(1)", "path_resolution(7)", "usermod(8)"),
        requires=("sudo", "useradd", "runuser", "stat"), packages=("sudo", "shadow-utils", "coreutils"),
        diagram={"kind": "permissions", "path": parts.pop("shown_path"), "users": parts.pop("shown_users")},
        **parts)


def _build(*, rng, users, group, directory, path, file_name, **_):
    owner, member = users[0], users[1]
    dir_mode, file_mode = rng.choice((0o750, 0o770, 0o710, 0o755)), rng.choice((0o640, 0o660, 0o600, 0o644))
    return {
        "title": f"Set up {file_name} for {group}",
        "scenario": f"The {group} team needs a new working area. The accounts {owner} and {member} and the "
                    f"group {group} already exist.",
        "requirements": (f"Create the directory {directory} and, inside it, the file {file_name}.",
                         f"Both belong to user {owner} and group {group}.",
                         f"The directory's mode is {dir_mode:04o}.",
                         f"The file's mode is {_symbolic(file_mode)}."),
        "constraints": ("Do not change any account or group.",),
        "learning": ("Create files and directories", "Set ownership", "Move between symbolic and octal modes"),
        "setup": {"groups": [group], "users": [{"name": owner}, {"name": member, "groups": [group]}]},
        "reference": [f"sudo mkdir {directory}", f"sudo touch {path}",
                      f"sudo chown {owner}:{group} {directory} {path}",
                      f"sudo chmod {dir_mode:04o} {directory}", f"sudo chmod {_symbolic(file_mode)} {path}"],
        "verify": (_stat(directory, owner, group, dir_mode), _stat(path, owner, group, file_mode)),
        "checks": (
            c.is_type(directory, "dir", area="Creating files and directories", skills=("files.manage",)),
            c.is_type(path, "file", area="Creating files and directories", skills=("files.manage",)),
            c.owned(directory, owner, group, area="Ownership (chown, chgrp)", skills=("perms.change",)),
            c.owned(path, owner, group, area="Ownership (chown, chgrp)", skills=("perms.change",)),
            c.mode_is(directory, dir_mode, area="Numeric modes", skills=("perms.change", "perms.read")),
            c.mode_is(path, file_mode, area="Symbolic and numeric modes", skills=("perms.change", "perms.read")),
            c.memberships(owner, [owner], area="Users and groups", skills=("perms.change",)),
            c.memberships(member, [member, group], area="Users and groups", skills=("perms.change",))),
        "hints": ("Three separate things: the objects must exist, have the right owners, then the right modes.",
                  "The manual pages for chown and chmod cover both notations. man chmod, section MODES.",
                  "Commands: mkdir, touch, chown user:group, chmod.",
                  f"sudo chown {owner}:{group} PATH   then   sudo chmod MODE PATH"),
        "shown_path": [directory, path], "shown_users": [owner, member],
    }


def _tighten(*, rng, users, group, other_group, directory, path, file_name, **_):
    owner, member = users[0], users[1]
    dir_mode, file_mode = rng.choice((0o750, 0o770)), rng.choice((0o640, 0o660))
    return {
        "title": f"Correct the ownership of {file_name}",
        "scenario": f"{directory} was copied from another system. Its ownership and modes are wrong: at the "
                    "moment anyone on the machine can change the file.",
        "requirements": (f"{directory} and {file_name} belong to user {owner} and group {group}.",
                         f"The directory's mode is {_symbolic(dir_mode)}.",
                         f"The file's mode is {file_mode:04o}."),
        "constraints": ("Do not delete and recreate the file: keep its contents.",),
        "learning": ("Read current ownership", "Change owner and group", "Use both notations"),
        "setup": {"groups": [group, other_group],
                  "users": [{"name": owner}, {"name": member, "groups": [group]}],
                  "dirs": [{"path": directory, "owner": "root", "group": other_group, "mode": "0777"}],
                  "files": [{"path": path, "owner": "root", "group": other_group, "mode": "0666",
                             "content": "Quarterly figures. Keep.\n"}]},
        "reference": [f"sudo chown {owner}:{group} {directory} {path}",
                      f"sudo chmod {_symbolic(dir_mode)} {directory}", f"sudo chmod {file_mode:04o} {path}"],
        "verify": (_stat(directory, owner, group, dir_mode), _stat(path, owner, group, file_mode),
                   ("the contents are unchanged", f"grep -qx 'Quarterly figures. Keep.' {path}")),
        "checks": (
            c.owned(directory, owner, group, area="Ownership (chown, chgrp)", skills=("perms.change",)),
            c.owned(path, owner, group, area="Ownership (chown, chgrp)", skills=("perms.change",)),
            c.mode_is(directory, dir_mode, area="Symbolic modes", skills=("perms.change", "perms.read")),
            c.mode_is(path, file_mode, area="Numeric modes", skills=("perms.change", "perms.read")),
            c.contents(path, _digest("Quarterly figures. Keep.\n"), area="Changing without destroying",
                       skills=("perms.change",))),
        "hints": ("Look before you change: what are the current owner, group and mode?",
                  "ls -ld shows a directory itself; stat shows the octal mode.",
                  "chown changes owner and group together; chmod changes the mode.",
                  f"sudo chown {owner}:{group} PATH...   then   sudo chmod u=...,g=...,o= DIRECTORY"),
        "shown_path": [directory, path], "shown_users": [owner, member],
    }


def _team_file(*, users, group, directory, path, file_name, **_):
    editor, reader, outsider = users
    return {
        "title": f"Decide who may touch {file_name}",
        "scenario": f"{path} holds figures that {editor} maintains. Members of {group}, such as {reader}, "
                    f"consult it. {outsider} works elsewhere in the company.",
        "requirements": (f"{editor} can read and change the file.",
                         f"{reader} can read it but cannot change it.",
                         f"{outsider} cannot read it or list the directory.",
                         f"Access for readers comes from membership of {group}, not from naming {reader}."),
        "constraints": ("Give no permissions to 'other'.", "Do not use ACLs.",
                        "Do not change group memberships."),
        "learning": ("Turn access rules into ownership and modes", "Know which class applies to whom",
                     "Give a directory only what is needed to reach a file"),
        "setup": {"groups": [group],
                  "users": [{"name": editor}, {"name": reader, "groups": [group]}, {"name": outsider}],
                  "dirs": [{"path": directory, "owner": "root", "group": "root", "mode": "0700"}],
                  "files": [{"path": path, "owner": "root", "group": "root", "mode": "0600",
                             "content": "Figures.\n"}]},
        "reference": [f"sudo chgrp {group} {directory}", f"sudo chmod 0750 {directory}",
                      f"sudo chown {editor}:{group} {path}", f"sudo chmod 0640 {path}",
                      f"sudo chown {editor} {directory}"],
        "verify": (_can(editor, "-r", path), _can(editor, "-w", path), _can(reader, "-r", path),
                   _can(reader, "-w", path, False), _can(outsider, "-r", path, False),
                   _can(outsider, "-r", directory, False),
                   ("no permissions for other", f"test \"$(stat -c %A {path} | cut -c8-10)\" = '---'")),
        "checks": (
            c.can(editor, "r", path, area="Permission classes", skills=("perms.change",)),
            c.can(editor, "w", path, area="Permission classes", skills=("perms.change",)),
            c.can(reader, "r", path, area="Group access", skills=("perms.change", "perms.directory")),
            c.can(reader, "w", path, False, area="Permission classes", skills=("perms.change",)),
            c.can(outsider, "r", path, False, area="Restricting others", skills=("perms.directory",)),
            c.can(outsider, "r", directory, False, area="Directory permissions", skills=("perms.directory",)),
            c.through_group(reader, path, group, area="Group access", skills=("users.ids", "perms.change")),
            c.no_other([directory, path], area="Restricting others", skills=("perms.change",)),
            c.no_acl([directory, path], area="Exercise constraints", skills=("perms.change",)),
            c.memberships(editor, [editor], area="Users and groups", skills=("users.ids",)),
            c.memberships(reader, [reader, group], area="Users and groups", skills=("users.ids",)),
            c.memberships(outsider, [outsider], area="Users and groups", skills=("users.ids",))),
        "hints": ("Sort the three people into the three classes first. Ownership decides the class.",
                  "The directory matters as much as the file: see path resolution in man 7 path_resolution.",
                  "Use chown or chgrp to choose the classes, then chmod.",
                  f"sudo chown {editor}:{group} FILE; the group then needs only read, and the directory "
                  "needs search permission for both."),
        "shown_path": [directory, path], "shown_users": [editor, reader, outsider],
    }


def _drop_box(*, users, group, directory, **_):
    first, second, outsider = users
    return {
        "title": f"A shared drop box for {group}",
        "scenario": f"{first} and {second} are members of {group} and exchange files through {directory}. "
                    f"{outsider} is not a member.",
        "requirements": (f"Any member of {group} can create files in {directory}.",
                         f"Every new file there belongs to group {group} automatically.",
                         "A member cannot delete or rename a file that another member owns.",
                         f"{outsider} cannot list or enter the directory."),
        "constraints": ("Do not use ACLs.", "Do not change group memberships."),
        "learning": ("Group inheritance on directories", "Restricted deletion",
                     "Directory permissions control names, not file contents"),
        "setup": {"groups": [group],
                  "users": [{"name": first, "groups": [group]}, {"name": second, "groups": [group]},
                            {"name": outsider}],
                  "dirs": [{"path": directory, "owner": "root", "group": "root", "mode": "0755"}]},
        "reference": [f"sudo chgrp {group} {directory}", f"sudo chmod 3770 {directory}"],
        "verify": (
            ("a member creates a file with the right group",
             f"runuser -u {first} -- touch {directory}/check && test \"$(stat -c %G {directory}/check)\" = {group}"),
            ("another member cannot delete it", f"! runuser -u {second} -- rm -f {directory}/check"),
            _can(outsider, "-x", directory, False)),
        "checks": (
            c.dropbox(directory, first, second, "create", group, area="Directory permissions",
                      skills=("perms.directory", "perms.change")),
            c.dropbox(directory, first, second, "inherit", group, area="SetGID on directories",
                      skills=("perms.directory",)),
            c.dropbox(directory, first, second, "protect", group, area="The sticky bit",
                      skills=("perms.directory",)),
            c.can(outsider, "r", directory, False, area="Restricting others", skills=("perms.directory",)),
            c.can(outsider, "x", directory, False, area="Restricting others", skills=("perms.directory",)),
            c.no_acl([directory], area="Exercise constraints", skills=("perms.change",)),
            c.memberships(first, [first, group], area="Users and groups", skills=("users.ids",)),
            c.memberships(second, [second, group], area="Users and groups", skills=("users.ids",)),
            c.memberships(outsider, [outsider], area="Users and groups", skills=("users.ids",))),
        "hints": ("Two of the requirements are not about read or write at all. There are special mode bits.",
                  "man chmod, 'RESTRICTED DELETION FLAG OR STICKY BIT' and 'SETUID AND SETGID BITS'.",
                  "chgrp, then chmod with a four-digit mode.",
                  "The leading digit is the sum of setgid (2) and sticky (1)."),
        "shown_path": [directory], "shown_users": [first, second, outsider],
    }


def _blocked_parent(*, users, group, directory, file_name, **_):
    reader, writer, outsider = users
    inner = f"{directory}/current"
    path = f"{inner}/{file_name}"
    return {
        "title": f"{reader} cannot open {file_name}",
        "scenario": f"{reader} is in group {group} and reports 'Permission denied' for {path}. A colleague "
                    "checked the file and says its permissions are correct.",
        "requirements": (f"{reader} can read {path}.",
                         f"Access comes through the group {group}.",
                         f"{outsider} still cannot read it."),
        "constraints": ("Do not change the file's owner, group or mode.",
                        "Give no new permissions to 'other'.", "Do not change accounts or memberships."),
        "learning": ("Follow path resolution", "Find the component that denies access",
                     "Grant the least that fixes it"),
        "setup": {"groups": [group],
                  "users": [{"name": reader, "groups": [group]}, {"name": writer}, {"name": outsider}],
                  "dirs": [{"path": directory, "owner": "root", "group": "root", "mode": "0700"},
                           {"path": inner, "owner": writer, "group": group, "mode": "0750"}],
                  "files": [{"path": path, "owner": writer, "group": group, "mode": "0640",
                             "content": "The answer is in the path.\n"}]},
        "reference": [f"sudo chgrp {group} {directory}", f"sudo chmod g+x {directory}"],
        "verify": (_can(reader, "-r", path), _can(outsider, "-r", path, False),
                   _stat(path, writer, group, 0o640)),
        "checks": (
            c.can(reader, "r", path, area="Path resolution", skills=("perms.diagnose", "perms.directory")),
            c.through_group(reader, path, group, area="Group access", skills=("perms.directory",)),
            c.can(outsider, "r", path, False, area="Restricting others", skills=("perms.directory",)),
            c.owned(path, writer, group, weight=0, area="Exercise constraints", skills=("perms.diagnose",)),
            c.mode_is(path, 0o640, weight=0, area="Exercise constraints", skills=("perms.diagnose",)),
            c.no_other([directory, inner, path], area="Granting the least", skills=("perms.directory",)),
            c.memberships(reader, [reader, group], area="Users and groups", skills=("perms.diagnose",)),
            c.memberships(writer, [writer], area="Users and groups", skills=("perms.diagnose",)),
            c.memberships(outsider, [outsider], area="Users and groups", skills=("perms.diagnose",))),
        "hints": ("The file is fine. What else is checked before the kernel gets to it?",
                  "man 7 path_resolution. The command namei -l PATH shows every component.",
                  "namei -l, then chgrp and chmod on the component that blocks.",
                  "One directory gives the group no search permission. Give its group the x bit only."),
        "shown_path": [directory, inner, path], "shown_users": [reader, writer, outsider],
    }


def _missing_member(*, users, group, other_group, directory, path, file_name, **_):
    reader, writer, outsider = users
    return {
        "title": f"{reader} was moved to {group} but has no access",
        "scenario": f"{reader} recently joined the {group} team and gets 'Permission denied' for {path}. "
                    "The rest of the team can read it, and the permissions look right.",
        "requirements": (f"{reader} can read {path}.",
                         f"{reader} keeps every group they already belong to.",
                         f"{outsider} still cannot read it."),
        "constraints": ("Do not change the owner or mode of the file or directory.",),
        "learning": ("Compare a user's identity with an object's group", "Add a supplementary group safely"),
        "setup": {"groups": [group, other_group],
                  "users": [{"name": reader, "groups": [other_group]}, {"name": writer},
                            {"name": outsider}],
                  "dirs": [{"path": directory, "owner": writer, "group": group, "mode": "0750"}],
                  "files": [{"path": path, "owner": writer, "group": group, "mode": "0640",
                             "content": "Team data.\n"}]},
        "reference": [f"sudo usermod -aG {group} {reader}"],
        "verify": (_can(reader, "-r", path), _can(outsider, "-r", path, False),
                   (f"{reader} kept {other_group}", f"id -nG {reader} | grep -qw {other_group}")),
        "checks": (
            c.can(reader, "r", path, area="Identity and group membership",
                  skills=("perms.diagnose", "perms.directory")),
            c.can(outsider, "r", path, False, area="Restricting others", skills=("perms.directory",)),
            c.memberships(reader, [reader, other_group], exact=False, critical=True,
                          area="Adding supplementary groups", skills=("perms.diagnose",)),
            c.mode_is(directory, 0o750, weight=0, area="Exercise constraints", skills=("perms.diagnose",)),
            c.mode_is(path, 0o640, weight=0, area="Exercise constraints", skills=("perms.diagnose",)),
            c.owned(directory, writer, weight=0, area="Exercise constraints", skills=("perms.diagnose",)),
            c.owned(path, writer, weight=0, area="Exercise constraints", skills=("perms.diagnose",))),
        "hints": ("Permissions are only half of the decision. The other half is who is asking.",
                  "id shows the groups a user has; man usermod shows how to change them.",
                  "id NAME, then usermod.",
                  "Supplementary groups are appended with -a together with -G. Without -a they are replaced."),
        "shown_path": [directory, path], "shown_users": [reader, writer, outsider],
    }
