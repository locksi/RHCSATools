"""Users, groups, password rules, sudo and default permissions."""

import random
from dataclasses import replace

from .. import checks as c
from .base import Exercise, Prompt, complete_solution, early

KEY = "accounts"
TITLE = "Users and groups"
SCENARIOS = {
    1: ("new-employee", "new-group", "set-password", "aging", "sudo-one", "umask-user"),
    2: ("onboard", "change-role", "account-defaults", "sudo-scoped", "umask-policy", "skeleton"),
    3: ("leaver", "locked-out", "rename-group", "uid-clash", "sudo-broken", "umask-fault"),
}
PEOPLE = ["amara", "bilal", "chiara", "dmitri", "elif", "fabio", "gwen", "hiro"]
TEAMS = ["finance", "design", "ops", "research", "support", "platform"]

CONCEPT = """An account is a line in /etc/passwd plus its ageing record in /etc/shadow; a group is a line in /etc/group.
A user has one primary group and any number of supplementary ones, read at login. useradd takes its
defaults from /etc/login.defs and /etc/default/useradd, and copies /etc/skel into a new home."""

EXAMPLE = """Task: create mia, UID 2500, shell /bin/bash, extra group web.

1. groupadd web          (only if it does not exist)
2. useradd -u 2500 -s /bin/bash -G web mia
3. passwd mia
4. Check: id mia; getent passwd mia; chage -l mia"""

PROMPTS = (
    Prompt(
        "append",
        "What is the difference between usermod -G and usermod -aG?",
        "-G replaces the supplementary groups with exactly the list given. -aG adds to the existing ones.",
        ("I said -G replaces", "I said -a appends"),
    ),
    Prompt(
        "lock",
        "What does locking a password with usermod -L stop, and what does it not stop?",
        "It stops password authentication. Other methods, such as SSH keys, are not stopped; expiring the "
        "account stops them all.",
        ("I mentioned SSH keys or other methods", "I mentioned account expiry"),
    ),
    Prompt(
        "sudo",
        "Why edit sudo rules in /etc/sudoers.d with visudo?",
        "visudo checks the syntax before saving, so a mistake cannot disable sudo.",
        ("I mentioned syntax checking",),
    ),
)

PREDICTIONS = {
    1: "Before you type: which file will change, and how will you check it?",
    2: "Before you type: list what each person should be able to do afterwards.",
    3: "Before you type: what does the account look like now, and what is different from what it should be?",
}


def survives(check):
    """The same requirement again after a reboot, so persistence is shown, not assumed."""
    return replace(
        check,
        key=f"{check.key}:after-reboot",
        requirement=f"{check.requirement} (after a reboot)",
        stage=c.REBOOT,
        weight=1,
        follows=(check.key,),
    )


def generate(level: int, scenario: str, seed: int) -> Exercise:
    rng = random.Random(f"{KEY}/{level}/{scenario}/{seed}")
    first, second = rng.sample(PEOPLE, 2)
    team, other = rng.sample(TEAMS, 2)
    parts = _BUILD[scenario](rng=rng, first=first, second=second, team=team, other=other)
    reference = parts.pop("reference")
    hints = (*parts.pop("hints"), complete_solution(reference))
    return Exercise(
        family=KEY,
        level=level,
        scenario_key=scenario,
        seed=seed,
        reference=tuple(reference),
        hints=hints,
        difficulty={1: "Foundation", 2: "Intermediate", 3: "Challenging"}[level],
        minutes={1: 8, 2: 12, 3: 18}[level],
        wrong=parts.pop("wrong", None) or early(reference),
        prediction=PREDICTIONS[level],
        concept=CONCEPT,
        prompts=PROMPTS,
        template="single",
        example=EXAMPLE,
        manuals=(
            "useradd(8)",
            "usermod(8)",
            "groupadd(8)",
            "passwd(1)",
            "chage(1)",
            "sudoers(5)",
            "visudo(8)",
            "login.defs(5)",
        ),
        requires=("useradd", "usermod", "chage", "visudo"),
        packages=("shadow-utils", "sudo"),
        diagram={},
        **parts,
    )


def _new_employee(*, rng, first, team, **_):
    uid = rng.randrange(2100, 2900)
    full = f"{first.title()} Okafor"
    shell = "/bin/bash"
    checks = (
        c.field_is(first, "uid", uid, f"has UID {uid}", area="useradd options", skills=("users.create", "users.ids")),
        c.field_is(first, "shell", shell, f"uses the shell {shell}", area="useradd options", skills=("users.create",)),
        c.field_is(
            first, "comment", full, f"has the full name {full}", area="useradd options", skills=("users.create",)
        ),
        c.in_groups(
            first, [team], area="Supplementary groups", skills=("users.create", "groups.membership", "users.ids")
        ),
    )
    return {
        "title": f"Add {first} to {team}",
        "scenario": f"{full} joins the {team} team. The group {team} exists.",
        "requirements": (
            f"Create the user {first} with UID {uid}, shell {shell} and full name '{full}'.",
            f"Make {first} a member of {team} as a supplementary group.",
        ),
        "constraints": ("Do not change other accounts.",),
        "learning": ("Create a user with options",),
        "skills": ("users.create", "users.ids", "groups.membership"),
        "setup": {"groups": [team]},
        "reference": [f"sudo useradd -u {uid} -s {shell} -c '{full}' -G {team} {first}"],
        "wrong": (("no options", (f"sudo useradd {first}",), ()),),
        "verify": (("UID and group", f'test "$(id -u {first})" = {uid} && id -nG {first} | grep -qw {team}'),),
        "checks": (*checks, survives(checks[0])),
        "hints": (
            "One command can set everything.",
            "man useradd: -u, -s, -c, -G.",
            "getent passwd shows the result.",
            "useradd -u UID -s SHELL -c 'NAME' -G GROUP USER",
        ),
    }


def _new_group(*, first, second, team, rng, **_):
    gid = rng.randrange(3100, 3900)
    checks = (
        c.in_groups(first, [team], area="Memberships", skills=("groups.manage", "groups.membership")),
        c.in_groups(second, [team], area="Memberships", skills=("groups.membership", "users.ids")),
    )
    return {
        "title": f"A group for {team}",
        "scenario": f"{first} and {second} form the new {team} team.",
        "requirements": (
            f"Create the group {team} with GID {gid}.",
            f"Add {first} and {second} to it without removing any other membership.",
        ),
        "constraints": (f"{first} is already in wheel-free group {'audit'}; keep it.",),
        "learning": ("Create a group", "Add members without losing memberships"),
        "skills": ("groups.manage", "groups.membership", "users.ids"),
        "setup": {"groups": ["audit"], "users": [{"name": first, "groups": ["audit"]}, {"name": second}]},
        "reference": [
            f"sudo groupadd -g {gid} {team}",
            f"sudo usermod -aG {team} {first}",
            f"sudo gpasswd -a {second} {team}",
        ],
        "verify": (
            (
                "memberships",
                f"id -nG {first} | grep -qw audit && id -nG {first} | grep -qw {team} && "
                f"id -nG {second} | grep -qw {team}",
            ),
            ("GID", f"getent group {team} | grep -q ':{gid}:'"),
        ),
        "wrong": (
            (
                "replaced memberships",
                (
                    f"sudo groupadd -g {gid} {team}",
                    f"sudo usermod -G {team} {first}",
                    f"sudo usermod -G {team} {second}",
                ),
                ("groups:",),
            ),
        ),
        "checks": (
            *checks,
            c.in_groups(first, ["audit"], area="Preserving memberships", skills=("groups.membership",), weight=0),
            survives(checks[0]),
        ),
        "hints": ("Create the group first.", "man groupadd: -g.", "usermod -aG appends.", "usermod -aG GROUP USER"),
    }


def _set_password(*, first, rng, **_):
    password = f"Start-{rng.randrange(100000, 999999)}"
    check = c.password_set(first, password, area="passwd", skills=("users.password",))
    return {
        "title": f"Give {first} a password",
        "scenario": f"The account {first} exists but has no password yet.",
        "requirements": (f"Set the password of {first} to {password}.",),
        "constraints": ("Do not change anything else about the account.",),
        "learning": ("Set another user's password",),
        "skills": ("users.password",),
        "setup": {"users": [{"name": first}]},
        "reference": [f"echo '{first}:{password}' | sudo chpasswd"],
        "wrong": (("another password", (f"echo '{first}:Wrong-123456' | sudo chpasswd",), ()),),
        "verify": (("a password is set", f"getent shadow {first} | cut -d: -f2 | grep -q '^\\$'"),),
        "checks": (check, survives(check)),
        "hints": (
            "passwd asks twice; only root may set another's.",
            "man passwd.",
            "sudo passwd USER",
            "chpasswd reads user:password lines.",
        ),
    }


def _aging(*, first, rng, **_):
    maximum, warn = rng.choice((60, 90, 120)), rng.choice((7, 10, 14))
    checks = (
        c.field_is(
            first,
            "max_days",
            maximum,
            f"must change the password every {maximum} days",
            area="chage",
            skills=("users.aging",),
        ),
        c.field_is(first, "warn_days", warn, f"is warned {warn} days before", area="chage", skills=("users.aging",)),
        c.field_is(
            first, "changed", 0, "must change the password at the next login", area="chage", skills=("users.aging",)
        ),
    )
    return {
        "title": f"Password rules for {first}",
        "scenario": f"Security policy applies to {first}.",
        "requirements": (
            f"The password of {first} expires after {maximum} days, with {warn} days of warning.",
            f"{first} must choose a new password at the next login.",
        ),
        "constraints": ("Do not change the password itself.",),
        "learning": ("Read and set password ageing",),
        "skills": ("users.aging",),
        "setup": {"users": [{"name": first, "password": "Temporary-1234"}]},
        "reference": [f"sudo chage -M {maximum} -W {warn} {first}", f"sudo chage -d 0 {first}"],
        "verify": (
            (
                "chage agrees",
                f"chage -l {first} | grep -q 'password must be changed' && "
                f"getent shadow {first} | cut -d: -f5 | grep -qx {maximum}",
            ),
        ),
        "checks": (*checks, survives(checks[0])),
        "hints": (
            "chage reads and changes ageing.",
            "chage -l shows current values.",
            "-M is the maximum, -W the warning.",
            "chage -d 0 forces a change.",
        ),
    }


def _sudo_one(*, first, team, **_):
    check = c.sudo_allows(first, "/usr/bin/systemctl", area="sudoers", skills=("sudo.grant",))
    return {
        "title": f"Let {first} manage services",
        "scenario": f"{first} is on call and must be able to run systemctl as root.",
        "requirements": (f"{first} may run /usr/bin/systemctl as root with sudo, through a file in /etc/sudoers.d.",),
        "constraints": (f"Do not add {first} to wheel.", "Grant nothing else."),
        "learning": ("Write a sudo drop-in and validate it",),
        "skills": ("sudo.grant",),
        "setup": {"users": [{"name": first}]},
        "reference": [
            f"echo '{first} ALL=(root) /usr/bin/systemctl' | sudo tee /etc/sudoers.d/{first}",
            f"sudo chmod 440 /etc/sudoers.d/{first}",
            "sudo visudo -c",
        ],
        "wrong": (
            ("everything granted", (f"echo '{first} ALL=(ALL) ALL' | sudo tee /etc/sudoers.d/{first}",), ("sudo:",)),
        ),
        "verify": (("listed", f"sudo -l -U {first} | grep -q systemctl"),),
        "checks": (
            check,
            c.sudo_allows(first, "/usr/bin/passwd", yes=False, area="Scope", skills=("sudo.grant",), weight=0),
            survives(check),
        ),
        "hints": (
            "Use a separate file.",
            "man sudoers: USER HOSTS=(RUNAS) COMMANDS.",
            "visudo -f edits safely.",
            "USER ALL=(root) /usr/bin/COMMAND",
        ),
    }


def _onboard(*, first, second, team, rng, **_):
    password = f"Welcome-{rng.randrange(100000, 999999)}"
    checks = (
        c.in_groups(
            first, [team], area="Users and groups", skills=("users.create", "groups.manage", "groups.membership")
        ),
        c.in_groups(second, [team], area="Users and groups", skills=("users.create", "groups.membership")),
        c.password_set(first, password, area="passwd", skills=("users.password",)),
        c.field_is(
            second, "shell", "/sbin/nologin", "cannot log in interactively", area="Shells", skills=("users.create",)
        ),
    )
    return {
        "title": f"Onboard the {team} team",
        "scenario": f"Two accounts are needed: {first}, a person, and {second}, a service account.",
        "requirements": (
            f"Create the group {team}.",
            f"Create {first} and {second} as members of {team}.",
            f"Set {first}'s password to {password}.",
            f"{second} must have the shell /sbin/nologin.",
        ),
        "constraints": (),
        "learning": ("Combine groups, accounts and passwords",),
        "skills": ("users.create", "groups.manage", "groups.membership", "users.password"),
        "setup": {},
        "reference": [
            f"sudo groupadd {team}",
            f"sudo useradd -G {team} {first}",
            f"sudo useradd -G {team} -s /sbin/nologin {second}",
            f"echo '{first}:{password}' | sudo chpasswd",
        ],
        "verify": (("members", f"id -nG {first} | grep -qw {team} && id -nG {second} | grep -qw {team}"),),
        "checks": (*checks, survives(checks[0])),
        "hints": (
            "Create the group before the users.",
            "useradd -G adds supplementary groups.",
            "-s sets the shell.",
            "groupadd, useradd -G ..., passwd",
        ),
    }


def _change_role(*, first, team, other, **_):
    checks = (
        c.in_groups(first, [other], area="usermod -aG", skills=("users.modify", "groups.membership")),
        c.in_groups(first, ["audit"], area="Keeping memberships", skills=("groups.membership",), weight=0),
        c.user_is(
            first,
            f"is no longer in {team}",
            lambda e: (team not in e["groups"], "groups " + ",".join(e["groups"])),
            f"not in {team}",
            key=f"notin:{first}",
            concept="group membership",
            explanation="gpasswd -d removes one membership.",
            area="gpasswd",
            skills=("groups.membership", "users.modify"),
        ),
    )
    return {
        "title": f"{first} moves to {other}",
        "scenario": f"{first} leaves {team} for {other}, and keeps the audit role.",
        "requirements": (f"{first} is a member of {other} and of audit, and no longer of {team}.",),
        "constraints": ("Keep the account and its files.",),
        "learning": ("Change memberships precisely",),
        "skills": ("users.modify", "groups.membership"),
        "setup": {"groups": [team, other, "audit"], "users": [{"name": first, "groups": [team, "audit"]}]},
        "reference": [f"sudo usermod -aG {other} {first}", f"sudo gpasswd -d {first} {team}"],
        "wrong": (("lost audit", (f"sudo usermod -G {other} {first}",), ("groups:",)),),
        "alternatives": (("one usermod -G", (f"sudo usermod -G {other},audit {first}",)),),
        "verify": (
            (
                "memberships",
                f"id -nG {first} | grep -qw {other} && ! id -nG {first} | grep -qw {team} && "
                f"id -nG {first} | grep -qw audit",
            ),
        ),
        "checks": (*checks, survives(checks[0])),
        "hints": (
            "List the current groups first.",
            "usermod -aG adds.",
            "gpasswd -d USER GROUP removes one.",
            "usermod -G sets the complete list.",
        ),
    }


def _account_defaults(*, first, rng, **_):
    maximum = rng.choice((30, 45, 60))
    checks = (
        c.default_is("PASS_MAX_DAYS", maximum, area="login.defs", skills=("users.defaults", "users.aging")),
        c.field_is(
            first,
            "max_days",
            maximum,
            f"has a {maximum}-day password limit",
            area="Existing accounts",
            skills=("users.aging",),
        ),
        c.user_is(
            "newhire",
            "was created after the change and has the limit",
            lambda e: (e.get("max_days") == maximum, f"max_days {e.get('max_days')}"),
            f"{maximum}",
            key="newhire",
            area="Defaults",
            skills=("users.defaults",),
        ),
    )
    return {
        "title": "Password age for everyone",
        "scenario": f"New accounts, and {first}, must change passwords every {maximum} days.",
        "requirements": (
            f"Set the default maximum password age for new accounts to {maximum} days.",
            f"Apply the same limit to {first}.",
            "Create the user newhire to show it works.",
        ),
        "constraints": (),
        "learning": ("Defaults for new accounts versus existing ones",),
        "skills": ("users.defaults", "users.aging"),
        "setup": {"users": [{"name": first}]},
        "reference": [
            f"sudo sed -i 's/^PASS_MAX_DAYS.*/PASS_MAX_DAYS {maximum}/' /etc/login.defs",
            f"sudo chage -M {maximum} {first}",
            "sudo useradd newhire",
        ],
        "wrong": (("only the existing user", (f"sudo chage -M {maximum} {first}", "sudo useradd newhire"), ()),),
        "verify": (("defaults", f"grep -Eq '^PASS_MAX_DAYS[[:space:]]+{maximum}' /etc/login.defs"),),
        "checks": (*checks, survives(checks[0])),
        "hints": (
            "Defaults affect only accounts made later.",
            "Look in /etc/login.defs.",
            "chage -M for existing accounts.",
            "Edit PASS_MAX_DAYS, then useradd.",
        ),
    }


def _sudo_scoped(*, first, second, team, **_):
    checks = (
        c.sudo_allows(first, "/usr/bin/systemctl restart chronyd", area="Command arguments", skills=("sudo.grant",)),
        c.sudo_allows(first, "/usr/bin/systemctl", yes=False, area="Scope", skills=("sudo.grant",), weight=0),
        c.sudo_allows(
            second, "/usr/bin/systemctl restart chronyd", area="Group rules", skills=("sudo.grant", "groups.membership")
        ),
    )
    rule = f"%{team} ALL=(root) /usr/bin/systemctl restart chronyd"
    return {
        "title": f"{team} may restart the time service",
        "scenario": f"Members of {team} ({first} and {second}) need exactly one command.",
        "requirements": (f"Members of {team} may run 'systemctl restart chronyd' as root, and nothing else.",),
        "constraints": ("Write one rule for the group, not one per person.",),
        "learning": ("Restrict sudo to a full command",),
        "skills": ("sudo.grant", "groups.membership"),
        "setup": {"groups": [team], "users": [{"name": first, "groups": [team]}, {"name": second, "groups": [team]}]},
        "reference": [f"echo '{rule}' | sudo tee /etc/sudoers.d/{team}", f"sudo chmod 440 /etc/sudoers.d/{team}"],
        "wrong": (
            (
                "whole systemctl",
                (f"echo '%{team} ALL=(root) /usr/bin/systemctl' | sudo tee /etc/sudoers.d/{team}",),
                (),
            ),
        ),
        "verify": (("listed", f"sudo -l -U {first} | grep -q 'restart chronyd'"),),
        "checks": (*checks, survives(checks[0])),
        "hints": (
            "A group name starts with %.",
            "Arguments in the rule limit the command.",
            "man sudoers, Cmnd_List.",
            "%GROUP ALL=(root) /usr/bin/systemctl restart chronyd",
        ),
    }


def _umask_policy(*, first, second, **_):
    checks = (
        c.umask_is(first, "027", area="umask", skills=("perms.umask",)),
        c.default_is("UMASK", "027", area="login.defs", skills=("users.defaults", "perms.umask")),
    )
    return {
        "title": "Private files by default",
        "scenario": f"Files created by {first} must not be readable by others.",
        "requirements": (
            f"A login shell of {first} has umask 027.",
            "Set UMASK 027 in /etc/login.defs for new accounts.",
        ),
        "constraints": ("Do not change existing files.",),
        "learning": ("Set a umask for one user and a default",),
        "skills": ("perms.umask", "users.defaults"),
        "setup": {"users": [{"name": first}]},
        "reference": [
            f"echo 'umask 027' | sudo tee -a /home/{first}/.bashrc",
            "sudo sed -i 's/^UMASK.*/UMASK 027/' /etc/login.defs",
        ],
        "verify": (("umask", f'test "$(runuser -l {first} -c umask)" = 0027'),),
        "checks": (*checks, survives(checks[0])),
        "hints": (
            "The umask is set by shell start-up files.",
            "A user's ~/.bashrc is read at login.",
            "The value 027 removes write for group and all for others.",
            "echo 'umask 027' >> ~USER/.bashrc",
        ),
    }


def _leaver(*, first, **_):
    checks = (
        c.field_is(first, "password", "locked", "cannot use a password", area="Locking", skills=("users.password",)),
        c.field_is(first, "shell", "/sbin/nologin", "cannot get a shell", area="Shells", skills=("users.modify",)),
        c.user_is(
            first,
            "has an expired account",
            lambda e: (0 <= e.get("expires", -1) <= 20000, f"expiry {e.get('expires')}"),
            "expired",
            key=f"expired:{first}",
            area="chage -E",
            skills=("users.aging",),
        ),
    )
    return {
        "title": f"{first} has left",
        "scenario": f"{first} left the company. The files must be kept, but nobody may log in.",
        "requirements": (
            f"Lock {first}'s password.",
            "Change the shell to /sbin/nologin.",
            "Expire the account as of today or earlier.",
        ),
        "constraints": ("Do not delete the account or its home.",),
        "learning": ("Disable an account without deleting it",),
        "skills": ("users.modify", "users.password", "users.aging"),
        "setup": {"users": [{"name": first, "password": "Temporary-1234"}]},
        "reference": [f"sudo usermod -L -s /sbin/nologin {first}", f"sudo chage -E 0 {first}"],
        "wrong": (("only locked", (f"sudo usermod -L {first}",), ("shell:",)),),
        "verify": (("locked", f"getent shadow {first} | cut -d: -f2 | grep -q '^!'"),),
        "checks": (*checks, survives(checks[0])),
        "hints": (
            "Locking a password alone leaves other ways in.",
            "usermod -L and -s.",
            "chage -E sets expiry.",
            "chage -E 0 USER",
        ),
    }


def _locked_out(*, first, rng, **_):
    password = f"Again-{rng.randrange(100000, 999999)}"
    checks = (
        c.field_is(first, "password", "set", "has a usable password", area="Unlocking", skills=("users.password",)),
        c.password_set(first, password, area="passwd", skills=("users.password",)),
        c.field_is(first, "expires", -1, "has no account expiry date", area="chage -E", skills=("users.aging",)),
        c.field_is(first, "shell", "/bin/bash", "has a login shell", area="usermod -s", skills=("users.modify",)),
    )
    return {
        "title": f"{first} cannot log in",
        "scenario": f"{first} reports that logging in no longer works. More than one thing may be wrong.",
        "requirements": (
            f"{first} can log in again with the password {password}, with /bin/bash.",
            "The account has no expiry date.",
        ),
        "constraints": ("Keep the same account and UID.",),
        "learning": ("Diagnose an account with getent, chage -l and passwd -S",),
        "skills": ("users.password", "users.aging", "users.modify"),
        "setup": {
            "users": [
                {"name": first, "password": "Temporary-1234", "locked": True, "expired": True, "shell": "/sbin/nologin"}
            ]
        },
        "reference": [
            f"echo '{first}:{password}' | sudo chpasswd",
            f"sudo chage -E -1 {first}",
            f"sudo usermod -s /bin/bash {first}",
        ],
        "wrong": (("password only", (f"echo '{first}:{password}' | sudo chpasswd",), ("expires:", "shell:")),),
        "verify": (
            (
                "usable",
                f"getent passwd {first} | grep -q ':/bin/bash$' && chage -l {first} | grep -q 'Account expires.*never'",
            ),
        ),
        "checks": (*checks, survives(checks[0])),
        "hints": (
            "Check lock, expiry and shell separately.",
            "passwd -S, chage -l, getent passwd.",
            "chage -E -1 removes expiry.",
            "chpasswd also unlocks.",
        ),
    }


def _rename_group(*, first, team, other, rng, **_):
    gid = rng.randrange(3100, 3900)
    checks = (
        c.in_groups(first, [other], area="groupmod -n", skills=("groups.manage", "groups.membership")),
        c.user_is(
            first,
            f"has no group named {team}",
            lambda e: (team not in e["groups"], ",".join(e["groups"])),
            f"{team} gone",
            key=f"notin:{first}",
            concept="group management",
            explanation="groupmod -n renames a group; members follow.",
            area="groupmod",
            skills=("groups.manage",),
        ),
    )
    return {
        "title": f"{team} becomes {other}",
        "scenario": f"The {team} department is renamed {other}. {first} is a member.",
        "requirements": (f"Rename the group {team} to {other}, and give it GID {gid}.",),
        "constraints": ("Members must stay members.",),
        "learning": ("Rename a group and change its GID",),
        "skills": ("groups.manage", "groups.membership"),
        "setup": {"groups": [team], "users": [{"name": first, "groups": [team]}]},
        "reference": [f"sudo groupmod -n {other} {team}", f"sudo groupmod -g {gid} {other}"],
        "wrong": (("new empty group", (f"sudo groupadd -g {gid} {other}",), ("groups:",)),),
        "verify": (("renamed", f"getent group {other} | grep -q ':{gid}:' && id -nG {first} | grep -qw {other}"),),
        "checks": (*checks, survives(checks[0])),
        "hints": (
            "Do not create a second group.",
            "man groupmod: -n, -g.",
            "Memberships follow a rename.",
            "groupmod -n NEW OLD",
        ),
    }


def _uid_clash(*, first, rng, **_):
    old, new = rng.randrange(2100, 2400), rng.randrange(2500, 2900)
    data = f"/srv/{first}-data"
    checks = (
        c.field_is(first, "uid", new, f"has UID {new}", area="usermod -u", skills=("users.modify", "users.ids")),
        c.owned(data, first, None, area="Files and UIDs", skills=("users.ids",), weight=0),
    )
    return {
        "title": f"Give {first} the right UID",
        "scenario": f"{first} has UID {old}, but must match UID {new} used on the file server. Files in {data} belong to {first}.",  # noqa: E501
        "requirements": (f"Change the UID of {first} to {new}.", f"{data} must still belong to {first}."),
        "constraints": ("Keep the account's name and home.",),
        "learning": ("UIDs are what files store",),
        "skills": ("users.modify", "users.ids"),
        "setup": {
            "users": [{"name": first, "uid": old}],
            "files": [{"path": data, "owner": first, "group": first, "mode": "0644", "content": "x\n"}],
        },
        "reference": [f"sudo usermod -u {new} {first}", f"sudo chown {first} {data}"],
        "wrong": (("files left behind", (f"sudo usermod -u {new} {first}",), ("owner:",)),),
        "verify": (("owner", f"test $(id -u {first}) = {new} && test $(stat -c %u {data}) = {new}"),),
        "checks": (*checks, survives(checks[0])),
        "hints": (
            "Files record numbers, not names.",
            "usermod -u changes the number.",
            "Files outside the home keep the old number.",
            "Find them with find -uid, then chown.",
        ),
    }


def _sudo_broken(*, first, **_):
    checks = (
        c.sudo_allows(first, "/usr/sbin/useradd", area="sudoers", skills=("sudo.grant",)),
        c.sudo_allows(first, "/usr/bin/passwd", yes=False, area="Scope", skills=("sudo.grant",), weight=0),
    )
    return {
        "title": f"The rule for {first} does not work",
        "scenario": f"{first} should be able to run /usr/sbin/useradd with sudo. A rule exists, but it does not.",
        "requirements": (f"{first} may run /usr/sbin/useradd as root with sudo.",),
        "constraints": ("Grant only that command.",),
        "learning": ("Read and correct a sudo rule",),
        "skills": ("sudo.grant",),
        "setup": {
            "users": [{"name": first}],
            "sudoers": [{"name": f"{first}-rule", "line": f"{first} ALL=(root) /usr/bin/useradd"}],
        },
        "reference": [f"echo '{first} ALL=(root) /usr/sbin/useradd' | sudo tee /etc/sudoers.d/{first}-rule"],
        "wrong": (
            ("everything", (f"echo '{first} ALL=(ALL) ALL' | sudo tee /etc/sudoers.d/{first}-rule",), ("sudo:",)),
        ),
        "verify": (("listed", f"sudo -l -U {first} | grep -q '/usr/sbin/useradd'"),),
        "checks": (*checks, survives(checks[0])),
        "hints": (
            "List what sudo thinks with sudo -l -U.",
            "Compare the path with command -v.",
            "The rule names a wrong path.",
            "Fix the path in /etc/sudoers.d.",
        ),
    }


def _umask_fault(*, first, **_):
    check = c.umask_is(first, "022", area="umask", skills=("perms.umask",))
    return {
        "title": f"{first}'s files are unreadable",
        "scenario": f"Colleagues cannot read the files {first} creates.",
        "requirements": (f"A login shell of {first} has umask 022.",),
        "constraints": ("Change the configuration, not the files.",),
        "learning": ("Find where a umask comes from",),
        "skills": ("perms.umask",),
        "setup": {"users": [{"name": first}], "umask": {"user": first, "value": "077"}},
        "reference": [f"sudo sed -i '/^umask 077/d' /home/{first}/.bashrc"],
        "wrong": (("changed only this session", ("umask 022",), ()),),
        "verify": (("umask", f'test "$(runuser -l {first} -c umask)" = 0022'),),
        "checks": (check, survives(check)),
        "hints": (
            "A umask is set somewhere at login.",
            "Look at the start-up files.",
            "grep -r umask ~USER /etc/profile*",
            "Remove the line in ~USER/.bashrc.",
        ),
    }


def _umask_user(*, first, **_):
    check = c.umask_is(first, "077", area="umask", skills=("perms.umask",))
    return {
        "title": f"Keep {first}'s new files private",
        "scenario": f"{first} works with sensitive data.",
        "requirements": (f"A login shell of {first} has umask 077.",),
        "constraints": ("Change only this user's settings.",),
        "learning": ("Set one user's umask",),
        "skills": ("perms.umask",),
        "setup": {"users": [{"name": first}]},
        "reference": [f"echo 'umask 077' | sudo tee -a /home/{first}/.bashrc"],
        "wrong": (("changed only this session", ("umask 077",), ()),),
        "verify": (("umask", f'test "$(runuser -l {first} -c umask)" = 0077'),),
        "checks": (check, survives(check)),
        "hints": (
            "A setting typed at the prompt lasts only for that shell.",
            "Start-up files run at login.",
            "~/.bashrc belongs to the user.",
            "Append umask 077 to it.",
        ),
    }


def _skeleton(*, first, team, **_):
    line = f"Read the {team} handbook."
    path = "/etc/skel/welcome.txt"
    checks = (
        c.text_is(path, [line], area="/etc/skel", skills=("users.defaults",)),
        c.text_is(
            f"/home/{first}/welcome.txt",
            [line],
            area="New home directories",
            skills=("users.create", "users.defaults"),
            key="copied",
        ),
        c.field_is(first, "shell", "/bin/bash", "has a login shell", area="useradd", skills=("users.create",)),
    )
    return {
        "title": "A welcome file for new users",
        "scenario": f"Every new account must start with a file welcome.txt. Then {first} joins.",
        "requirements": (
            f"New home directories contain welcome.txt with the line: {line}",
            f"Create the user {first}.",
        ),
        "constraints": ("Do not copy the file into the home by hand.",),
        "learning": ("What useradd copies",),
        "skills": ("users.defaults", "users.create"),
        "setup": {},
        "reference": [f"echo '{line}' | sudo tee /etc/skel/welcome.txt", f"sudo useradd {first}"],
        "wrong": (
            (
                "user made first",
                (f"sudo useradd {first}", f"echo '{line}' | sudo tee /etc/skel/welcome.txt"),
                ("copied",),
            ),
        ),
        "verify": (("copied", f"grep -qx '{line}' /home/{first}/welcome.txt"),),
        "checks": (*checks, survives(checks[0])),
        "hints": (
            "useradd copies a template directory.",
            "Look at /etc/skel.",
            "Create the file before the user.",
            "echo ... > /etc/skel/welcome.txt ; useradd USER",
        ),
    }


_BUILD = {
    "new-employee": _new_employee,
    "new-group": _new_group,
    "set-password": _set_password,
    "aging": _aging,
    "sudo-one": _sudo_one,
    "onboard": _onboard,
    "change-role": _change_role,
    "account-defaults": _account_defaults,
    "sudo-scoped": _sudo_scoped,
    "umask-policy": _umask_policy,
    "leaver": _leaver,
    "locked-out": _locked_out,
    "rename-group": _rename_group,
    "uid-clash": _uid_clash,
    "sudo-broken": _sudo_broken,
    "umask-fault": _umask_fault,
    "umask-user": _umask_user,
    "skeleton": _skeleton,
}
