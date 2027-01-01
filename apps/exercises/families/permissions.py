"""File permissions: configure, choose from constraints, and diagnose."""
import hashlib
import random

from .. import checks as c
from .base import Exercise, Prompt, complete_solution, early

KEY = "permissions"
TITLE = "File permissions"
SCENARIOS = {1: ("build", "tighten", "script", "handover", "publish"),
             2: ("team-file", "drop-box", "acl-exception", "listing", "shared-edit"),
             3: ("blocked-parent", "missing-member", "acl-mask", "wrong-owner", "exposed")}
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
             (3, "missing-member"): _missing_member, (1, "script"): _script, (1, "handover"): _handover,
             (1, "publish"): _publish, (2, "acl-exception"): _acl_exception, (2, "listing"): _listing,
             (2, "shared-edit"): _shared_edit, (3, "acl-mask"): _acl_mask, (3, "wrong-owner"): _wrong_owner,
             (3, "exposed"): _exposed}[(level, scenario)]
    # Drawn only where it is used: a draw for the older scenarios would change their other values,
    # and exercises started before would no longer be generated the same.
    fourth = (rng.choice([u for u in USERS if u not in (first, second, third)])
              if scenario in ("acl-mask", "wrong-owner", "exposed") else "")
    parts = build(rng=rng, users=(first, second, third), fourth=fourth, group=group, other_group=other_group,
                  directory=directory, path=path, file_name=file_name)
    reference = parts.pop("reference")
    hints = (*parts.pop("hints"), complete_solution(reference))
    return Exercise(
        family=KEY, level=level, scenario_key=scenario, seed=seed, reference=tuple(reference), hints=hints,
        difficulty={1: "Foundation", 2: "Intermediate", 3: "Challenging"}[level],
        skills=parts.pop("skills", SKILLS[level]), minutes={1: 10, 2: 15, 3: 20}[level],
        wrong=parts.pop("wrong", None) or early(reference),
        prediction=PREDICTIONS[level], concept=CONCEPT, prompts=PROMPTS, template="single", example=EXAMPLE,
        manuals=("chmod(1)", "chown(1)", "stat(1)", "namei(1)", "path_resolution(7)", "usermod(8)",
                 "setfacl(1)", "acl(5)"),
        requires=("sudo", "useradd", "runuser", "stat", "setfacl"),
        packages=("sudo", "shadow-utils", "coreutils", "acl"),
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
                  skills=("perms.diagnose", "perms.directory", "users.ids")),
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


NOTE = "Keep this text.\n"


def _file(path, owner, group, mode, content=NOTE, **extra):
    return {"path": path, "owner": owner, "group": group, "mode": mode, "content": content, **extra}


def _dir(path, owner, group, mode, **extra):
    return {"path": path, "owner": owner, "group": group, "mode": mode, **extra}


def _same(path, area, skills, content=NOTE):
    return c.contents(path, _digest(content), area=area, skills=skills)


def _guard_members(names_groups, skills):
    return [c.memberships(user, groups, area="Users and groups", skills=skills) for user, groups in names_groups]


def _script(*, users, group, directory, **_):
    owner, member, outsider = users
    path, body = f"{directory}/report.sh", "#!/usr/bin/bash\necho report\n"
    backup = f"{path}.orig"
    run = ("perms.change", "perms.read")
    return {
        "title": f"Make the report script runnable by {group}",
        "scenario": f"{path} was copied into place and nobody can run it. {owner} maintains it, members of "
                    f"{group} (such as {member}) run it, and it is none of {outsider}'s business.",
        "requirements": (f"The script belongs to user {owner} and group {group}.",
                         "Its mode is rwx for the user, r-x for the group and nothing for other.",
                         f"A copy of the script is kept beside it as {backup}."),
        "constraints": ("Do not change the script's contents.",),
        "learning": ("Execute permission on a file", "Difference between reading and running"),
        "setup": {"groups": [group],
                  "users": [{"name": owner}, {"name": member, "groups": [group]}, {"name": outsider}],
                  "dirs": [_dir(directory, "root", "root", "0755")],
                  "files": [_file(path, "root", "root", "0644", body)]},
        "reference": [f"sudo cp {path} {backup}", f"sudo chown {owner}:{group} {path}", f"sudo chmod 0750 {path}"],
        "verify": (_stat(path, owner, group, 0o750), _can(member, "-x", path), _can(outsider, "-r", path, False),
                   ("a copy is kept", f"cmp -s {path} {backup}")),
        "checks": (
            c.owned(path, owner, group, area="Ownership (chown, chgrp)", skills=("perms.change",)),
            c.mode_is(path, 0o750, area="Execute permission", skills=run),
            c.can(owner, "x", path, area="Execute permission", skills=run),
            c.can(member, "x", path, area="Execute permission", skills=run),
            c.can(outsider, "r", path, False, area="Restricting others", skills=run),
            _same(path, "Changing without destroying", ("perms.change",), body),
            c.is_type(backup, "file", area="Copying files", skills=("files.manage",)),
            c.contents(backup, _digest(body), weight=2, critical=False, area="Copying files",
                       skills=("files.manage",)),
            *_guard_members([(owner, [owner]), (member, [member, group])], ("perms.change",))),
        "skills": ("files.manage", "perms.read", "perms.change"),
        "hints": ("Running a script needs two permissions on it, and one of them is not set.",
                  "man chmod: x on a file means execute. Check the current mode with stat or ls -l.",
                  "chown user:group, then chmod.", f"sudo chown {owner}:{group} SCRIPT; sudo chmod 0750 SCRIPT"),
        "shown_path": [directory, path], "shown_users": [owner, member, outsider],
    }


def _handover(*, users, group, directory, file_name, **_):
    old, new, member = users
    first, second = f"{directory}/{file_name}", f"{directory}/archive.log"
    paths = (directory, first, second)
    return {
        "title": f"Hand {old}'s project over to {new}",
        "scenario": f"{old} has moved on. Everything in {directory} is now {new}'s responsibility, and the "
                    f"group {group} keeps the access it has today.",
        "requirements": (f"{directory} and everything in it belong to user {new} and group {group}.",
                         "All modes stay as they are."),
        "constraints": ("Do not delete, copy or recreate the files.", f"Do not remove the account {old}."),
        "learning": ("Change ownership of a whole tree", "Check that modes were not touched"),
        "skills": ("files.manage", "perms.change", "users.ids"),
        "setup": {"groups": [group],
                  "users": [{"name": old}, {"name": new}, {"name": member, "groups": [group]}],
                  "dirs": [_dir(directory, old, old, "0750")],
                  "files": [_file(first, old, old, "0640"), _file(second, old, old, "0600")]},
        "reference": [f"sudo chown -R {new}:{group} {directory}"],
        "verify": (_stat(directory, new, group, 0o750), _stat(first, new, group, 0o640),
                   _stat(second, new, group, 0o600)),
        "checks": (
            *(c.owned(p, new, group, area="Recursive ownership", skills=("perms.change", "files.manage"))
              for p in paths),
            *(c.mode_is(p, m, weight=0, area="Exercise constraints", skills=("perms.change",))
              for p, m in zip(paths, (0o750, 0o640, 0o600), strict=True)),
            _same(first, "Preserving data", ("files.manage",)), _same(second, "Preserving data", ("files.manage",))),
        "hints": ("One command can act on a directory and everything below it.",
                  "man chown, the -R option.", "chown -R user:group DIRECTORY",
                  f"sudo chown -R {new}:{group} {directory}"),
        "shown_path": [directory, first], "shown_users": [new, member, old],
    }


def _publish(*, users, group, directory, file_name, **_):
    first, second, outsider = users
    one, two = f"{directory}/{file_name}", f"{directory}/readme.txt"
    skills = ("perms.directory", "perms.read", "perms.change")
    return {
        "title": f"Publish reference documents to {group}",
        "scenario": f"{directory} holds documents that members of {group}, such as {first} and {second}, must "
                    "consult but never change. Root remains their owner.",
        "requirements": (f"Members of {group} can list {directory} and read both files.",
                         "Members cannot create, change or delete anything there.",
                         "Everyone else has no access at all."),
        "constraints": ("Keep root as the owner.", "Do not change group memberships."),
        "learning": ("What r and x mean on a directory compared with a file",),
        "setup": {"groups": [group],
                  "users": [{"name": first, "groups": [group]}, {"name": second, "groups": [group]},
                            {"name": outsider}],
                  "dirs": [_dir(directory, "root", "root", "0700")],
                  "files": [_file(one, "root", "root", "0600"), _file(two, "root", "root", "0600")]},
        "reference": [f"sudo chgrp {group} {directory} {one} {two}", f"sudo chmod 0750 {directory}",
                      f"sudo chmod 0640 {one} {two}"],
        "verify": (_can(first, "-r", one), _can(second, "-r", two), _can(first, "-w", directory, False),
                   _can(outsider, "-x", directory, False)),
        "checks": (
            c.can(first, "r", directory, area="Directory permissions", skills=skills),
            c.can(first, "x", directory, area="Directory permissions", skills=skills),
            c.can(first, "r", one, area="Group access", skills=skills),
            c.can(second, "r", two, area="Group access", skills=skills),
            c.can(first, "w", directory, False, area="Directory permissions", skills=skills),
            c.can(first, "w", one, False, area="Permission classes", skills=skills),
            c.can(outsider, "x", directory, False, area="Restricting others", skills=skills),
            c.owned(directory, "root", weight=0, area="Exercise constraints", skills=("perms.change",)),
            c.no_other([directory, one, two], area="Restricting others", skills=("perms.change",)),
            _same(one, "Preserving data", ("perms.change",)),
            *_guard_members([(first, [first, group]), (outsider, [outsider])], ("perms.change",))),
        "hints": ("A directory and a file need different bits for looking without touching.",
                  "man chmod; on a directory r lists and x enters.", "chgrp, then chmod the directory and files "
                  "with different modes.", "Directory: rwx r-x ---. Files: rw- r-- ---."),
        "shown_path": [directory, one], "shown_users": [first, second, outsider],
    }


def _acl_exception(*, users, group, directory, path, file_name, **_):
    owner, member, auditor = users
    skills = ("perms.directory", "perms.change", "perms.acl")
    return {
        "title": f"Let {auditor} read one file",
        "scenario": f"{auditor}, an auditor who is not in {group}, needs to read {path} for a month. Nobody "
                    "else's access may change.",
        "requirements": (f"{auditor} can read {path}.",
                         f"{auditor} cannot change the file or list {directory}.",
                         f"{member} keeps read access and gains nothing."),
        "constraints": ("Do not change any owner or owning group.", "Do not change group memberships.",
                        "Give no permissions to 'other'."),
        "learning": ("Grant one person access with an ACL", "An ACL also has to reach through the directory"),
        "setup": {"groups": [group],
                  "users": [{"name": owner}, {"name": member, "groups": [group]}, {"name": auditor}],
                  "dirs": [_dir(directory, owner, group, "0750")],
                  "files": [_file(path, owner, group, "0640")]},
        "reference": [f"sudo setfacl -m u:{auditor}:x {directory}", f"sudo setfacl -m u:{auditor}:r {path}"],
        "verify": (_can(auditor, "-r", path), _can(auditor, "-w", path, False),
                   _can(auditor, "-r", directory, False), _can(member, "-r", path)),
        "checks": (
            c.can(auditor, "r", path, area="Access control lists", skills=skills),
            c.can(auditor, "w", path, False, area="Granting the least", skills=skills),
            c.can(auditor, "r", directory, False, area="Granting the least", skills=skills),
            c.can(member, "r", path, weight=0, area="Keeping existing access", skills=skills),
            c.can(member, "w", path, False, area="Granting the least", skills=skills),
            c.owned(path, owner, group, weight=0, area="Exercise constraints", skills=("perms.change",)),
            c.owned(directory, owner, group, weight=0, area="Exercise constraints", skills=("perms.change",)),
            c.no_other([directory, path], area="Restricting others", skills=("perms.change",)),
            *_guard_members([(auditor, [auditor]), (member, [member, group])], ("perms.change",))),
        "hints": ("Owner, group and other cannot express one more person. Something else can.",
                  "man setfacl and getfacl. Remember the directory on the way to the file.",
                  "setfacl -m u:NAME:PERMS on the directory and on the file.",
                  f"sudo setfacl -m u:{auditor}:x DIRECTORY; sudo setfacl -m u:{auditor}:r FILE"),
        "shown_path": [directory, path], "shown_users": [owner, member, auditor],
    }


def _listing(*, users, group, directory, path, file_name, **_):
    lead, partner, outsider = users
    skills = ("perms.directory", "perms.change", "users.ids")
    return {
        "title": "Open by name, but no browsing",
        "scenario": f"{lead} keeps files in {directory}. {partner}, in group {group}, is told exact file names "
                    "and must be able to open those files without being able to see what else is there.",
        "requirements": (f"{lead} can list the directory and create files in it.",
                         f"{partner} can read {path} through membership of {group}.",
                         f"{partner} cannot list {directory} or create anything in it.",
                         f"{outsider} can do none of this."),
        "constraints": ("Do not use ACLs.", "Give no permissions to 'other'.", "Do not change group memberships."),
        "learning": ("Search permission without read permission on a directory",),
        "setup": {"groups": [group],
                  "users": [{"name": lead}, {"name": partner, "groups": [group]}, {"name": outsider}],
                  "dirs": [_dir(directory, "root", "root", "0700")],
                  "files": [_file(path, "root", "root", "0600")]},
        "reference": [f"sudo chown {lead}:{group} {directory} {path}", f"sudo chmod 0710 {directory}",
                      f"sudo chmod 0640 {path}"],
        "verify": (_can(partner, "-r", path), _can(partner, "-r", directory, False), _can(lead, "-w", directory),
                   _can(outsider, "-r", path, False)),
        "checks": (
            c.can(lead, "r", directory, area="Directory permissions", skills=skills),
            c.can(lead, "w", directory, area="Directory permissions", skills=skills),
            c.can(partner, "r", path, area="Search without listing", skills=skills),
            c.through_group(partner, path, group, area="Group access", skills=("users.ids", "perms.change")),
            c.can(partner, "r", directory, False, area="Search without listing", skills=skills),
            c.can(partner, "w", directory, False, area="Directory permissions", skills=skills),
            c.can(outsider, "r", path, False, area="Restricting others", skills=skills),
            c.no_other([directory, path], area="Restricting others", skills=("perms.change",)),
            c.no_acl([directory, path], area="Exercise constraints", skills=("perms.change",)),
            _same(path, "Preserving data", ("perms.change",)),
            *_guard_members([(partner, [partner, group]), (lead, [lead])], ("users.ids",))),
        "hints": ("On a directory, reading the names and passing through are separate permissions.",
                  "man 7 path_resolution, 'search permission'.", "chown, then a directory mode with only x for "
                  "the group.", "The directory needs rwx --x ---."),
        "shown_path": [directory, path], "shown_users": [lead, partner, outsider],
    }


def _shared_edit(*, users, group, directory, **_):
    first, second, outsider = users
    behaviour = ("perms.directory", "perms.change")
    return {
        "title": f"{group} members cannot edit each other's files",
        "scenario": f"{first} and {second} of {group} will work together in {directory}. Each must be able to "
                    "change the files the other creates there, without either of them changing their settings.",
        "requirements": (f"Members of {group} can create files in {directory}.",
                         f"New files there belong to group {group}.",
                         "Another member can change a newly created file.",
                         f"{outsider} cannot list or enter the directory."),
        "constraints": ("Do not change umask settings or accounts.", "Give no permissions to 'other'."),
        "learning": ("SetGID directories", "Default ACLs decide the permissions of new files"),
        "setup": {"groups": [group],
                  "users": [{"name": first, "groups": [group]}, {"name": second, "groups": [group]},
                            {"name": outsider}],
                  "dirs": [_dir(directory, "root", "root", "0755")]},
        "reference": [f"sudo chgrp {group} {directory}", f"sudo chmod 2770 {directory}",
                      f"sudo setfacl -d -m g::rwx {directory}"],
        "verify": (("a member creates a file another member can change",
                    f"runuser -u {first} -- touch {directory}/check && runuser -u {second} -- "
                    f"test -w {directory}/check"), _can(outsider, "-x", directory, False)),
        "checks": (
            c.dropbox(directory, first, second, "create", group, area="Directory permissions", skills=behaviour),
            c.dropbox(directory, first, second, "inherit", group, area="SetGID on directories",
                      skills=behaviour),
            c.dropbox(directory, first, second, "edit", group, area="Default ACLs",
                      skills=(*behaviour, "perms.acl")),
            c.can(outsider, "x", directory, False, area="Restricting others", skills=("perms.directory",)),
            *_guard_members([(first, [first, group]), (second, [second, group]), (outsider, [outsider])],
                            ("perms.change",))),
        "hints": ("The group of a new file and its permissions are decided by two different things.",
                  "man chmod (SetGID on directories) and man setfacl (default ACLs, -d).",
                  "chgrp, chmod 2770, setfacl -d -m.", f"sudo setfacl -d -m g::rwx {directory}"),
        "shown_path": [directory], "shown_users": [first, second, outsider],
    }


def _acl_mask(*, users, fourth, group, directory, path, file_name, **_):
    writer, reader, member = users
    skills = ("perms.diagnose", "perms.directory", "perms.acl")
    return {
        "title": f"The grant to {reader} stopped working",
        "scenario": f"{reader} was granted access to {path} last month. Today {reader} and the {group} team "
                    f"all get 'Permission denied', after {writer} 'tidied the permissions'.",
        "requirements": (f"{reader} can read {path}.", f"{member}, of {group}, can read it again.",
                         f"Neither of them can change it, and {fourth} still cannot read it."),
        "constraints": ("Do not change ownership or group memberships.", "Give no permissions to 'other'."),
        "learning": ("Read effective ACL permissions", "What the mask limits"),
        "setup": {"groups": [group],
                  "users": [{"name": writer}, {"name": reader}, {"name": member, "groups": [group]},
                            {"name": fourth}],
                  "dirs": [_dir(directory, writer, group, "0750", acl=[f"u:{reader}:--x"])],
                  "files": [_file(path, writer, group, "0640", acl=[f"u:{reader}:r--", "m::---"])]},
        "reference": [f"sudo setfacl -m m::r {path}"],
        "verify": (_can(reader, "-r", path), _can(member, "-r", path), _can(reader, "-w", path, False),
                   _can(fourth, "-r", path, False)),
        "checks": (
            c.can(reader, "r", path, area="The ACL mask", skills=skills),
            c.can(member, "r", path, area="The ACL mask", skills=skills),
            c.can(reader, "w", path, False, area="Granting the least", skills=skills),
            c.can(member, "w", path, False, area="Granting the least", skills=skills),
            c.can(fourth, "r", path, False, area="Restricting others", skills=skills),
            c.owned(path, writer, group, weight=0, area="Exercise constraints", skills=("perms.diagnose",)),
            c.no_other([directory, path], area="Restricting others", skills=("perms.diagnose",)),
            _same(path, "Preserving data", ("perms.diagnose",)),
            *_guard_members([(reader, [reader]), (member, [member, group])], ("perms.diagnose",))),
        "hints": ("The entry for the user is still there. Something limits what it is worth.",
                  "getfacl shows '#effective' comments; man 5 acl explains the mask.",
                  "getfacl FILE, then setfacl on the mask (or chmod g=...).",
                  "With an ACL present, the group bits shown by ls are the mask."),
        "shown_path": [directory, path], "shown_users": [reader, member, writer],
    }


def _wrong_owner(*, users, fourth, group, directory, path, file_name, **_):
    service, member, maintainer = users
    skills = ("perms.diagnose", "perms.directory")
    return {
        "title": f"{service} cannot write after a restore",
        "scenario": f"{directory} was restored from backup last night. The account {service} writes {path} and "
                    f"creates files beside it; members of {group}, such as {member}, read them. This morning "
                    "both fail. The modes are as they always were.",
        "requirements": (f"{service} can create files in {directory} and change {file_name}.",
                         f"{member} can read the file but not change it.", f"{fourth} cannot read it."),
        "constraints": ("Do not change any mode.", "Give no permissions to 'other'.",
                        "Do not change accounts or memberships."),
        "learning": ("Separate ownership faults from mode faults", "Repair a tree after a restore"),
        "setup": {"groups": [group],
                  "users": [{"name": service}, {"name": member, "groups": [group]}, {"name": fourth}],
                  "dirs": [_dir(directory, "root", "root", "0750")],
                  "files": [_file(path, "root", "root", "0640")]},
        "reference": [f"sudo chown -R {service}:{group} {directory}"],
        "verify": (_can(service, "-w", path), _can(service, "-w", directory), _can(member, "-r", path),
                   _can(member, "-w", path, False), _can(fourth, "-r", path, False)),
        "checks": (
            c.can(service, "w", directory, area="Diagnosing ownership", skills=skills),
            c.can(service, "w", path, area="Diagnosing ownership", skills=skills),
            c.can(member, "r", path, area="Group access", skills=skills),
            c.can(member, "w", path, False, area="Granting the least", skills=skills),
            c.can(fourth, "r", path, False, area="Restricting others", skills=skills),
            c.mode_is(directory, 0o750, weight=0, area="Exercise constraints", skills=("perms.diagnose",)),
            c.mode_is(path, 0o640, weight=0, area="Exercise constraints", skills=("perms.diagnose",)),
            _same(path, "Preserving data", ("perms.diagnose",)),
            *_guard_members([(service, [service]), (member, [member, group])], ("perms.diagnose",))),
        "hints": ("The modes are right. What do they apply to?", "ls -ld and ls -l; compare with id.",
                  "chown with -R.", "The owner should be the account that writes, the group the readers."),
        "shown_path": [directory, path], "shown_users": [service, member, fourth],
    }


def _exposed(*, users, fourth, group, directory, path, file_name, **_):
    owner, member, outsider = users
    script, body = f"{directory}/refresh.sh", "#!/usr/bin/bash\necho refresh\n"
    skills = ("perms.diagnose", "perms.change")
    return {
        "title": f"Audit findings in {directory}",
        "scenario": f"An audit found that anyone can change files in {directory} and that a helper script runs "
                    f"with its owner's identity. {owner} maintains it; members of {group}, such as {member}, "
                    "use it.",
        "requirements": (f"{outsider} can neither read the data file nor create anything in the directory.",
                         f"{member} can read the file but not change it; {owner} can still change it.",
                         f"The script {script} has mode 0750."),
        "constraints": ("Keep the contents of both files.", "Do not change ownership or memberships."),
        "learning": ("Spot world-writable objects and SetUID scripts", "Fix exposure without breaking use"),
        "setup": {"groups": [group],
                  "users": [{"name": owner}, {"name": member, "groups": [group]}, {"name": outsider}],
                  "dirs": [_dir(directory, owner, group, "0777")],
                  "files": [_file(path, owner, group, "0666"), _file(script, owner, group, "4755", body)]},
        "reference": [f"sudo chmod o= {directory}", f"sudo chmod 0640 {path}", f"sudo chmod 0750 {script}"],
        "verify": (_can(outsider, "-r", path, False), _can(outsider, "-w", directory, False),
                   _can(member, "-w", path, False), _can(owner, "-w", path), _stat(script, owner, group, 0o750)),
        "checks": (
            c.can(outsider, "r", path, False, weight=2, area="Removing access for other", skills=skills),
            c.can(outsider, "w", directory, False, weight=2, area="World-writable directories", skills=skills),
            c.can(member, "w", path, False, weight=2, area="Group permissions", skills=skills),
            c.can(member, "r", path, weight=0, area="Keeping existing access", skills=skills),
            c.can(owner, "w", path, weight=0, area="Keeping existing access", skills=skills),
            c.mode_is(script, 0o750, area="SetUID and special bits", skills=skills),
            c.owned(path, owner, group, weight=0, area="Exercise constraints", skills=("perms.diagnose",)),
            _same(path, "Preserving data", ("perms.diagnose",)), _same(script, "Preserving data",
                                                                       ("perms.diagnose",), body)),
        "hints": ("Three objects, three different problems. Read each mode in full, four digits.",
                  "stat -c '%a %U %G %n'; man chmod on SetUID.", "chmod on each object.",
                  "A leading 4 is SetUID; the last digit is 'other'."),
        "shown_path": [directory, path], "shown_users": [owner, member, outsider],
    }
