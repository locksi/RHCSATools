"""Shell environment, editing files, switching users, local documentation and special permission bits."""

import random

from .. import checks as c
from .base import Exercise, Prompt, complete_solution, early

KEY = "basics"
TITLE = "Environment, editing, documentation and special bits"
SCENARIOS = {
    1: ("env-variable", "edit-line", "run-as", "doc-path", "setgid-dir"),
    2: ("env-umask", "edit-config", "login-shell", "doc-example", "sticky-dir"),
    3: ("env-system", "edit-repair", "handover", "doc-manpage", "shared-spool"),
}
SITES = ("billing", "intranet", "warehouse", "reporting", "staging", "archive", "monitoring", "print")
PEOPLE = ("amira", "bjorn", "chen", "dalia", "emre", "farah", "goran", "hana")
CONCEPT = """A login shell reads /etc/profile, /etc/profile.d and the user's ~/.bash_profile, which usually reads
~/.bashrc. `su - NAME` starts a login shell as another user. Installed packages document themselves in
/usr/share/doc and man pages. SetGID on a directory gives new files its group; the sticky bit lets only owners
remove their files."""
EXAMPLE = """Task: give user kim the variable PROJECT=atlas in every login.

1. echo 'export PROJECT=atlas' | sudo tee -a /home/kim/.bash_profile
2. sudo su - kim -c 'echo $PROJECT'"""
PROMPTS = (
    Prompt("login", "What is different about `su -` compared with `su`?",
           "`su -` starts a login shell with the target user's environment.", ("I mentioned the environment",)),  # fmt: skip  # noqa: E501
    Prompt("export", "What does export add to a shell variable?", "Child processes receive it.",
           ("I said children inherit it",)),  # fmt: skip
    Prompt("sticky", "What does the sticky bit on a directory prevent?",
           "Users removing or renaming files owned by others.", ("I mentioned other people's files",)),  # fmt: skip
)
PREDICTIONS = {
    1: "Before you type: how will you show that it worked?",
    2: "Before you type: which file is read, and when?",
    3: "Before you type: write down each requirement and its check.",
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
        difficulty={1: "Foundation", 2: "Intermediate", 3: "Challenging"}[level], minutes={1: 7, 2: 10, 3: 15}[level],
        wrong=parts.pop("wrong", None) or early(reference), prediction=PREDICTIONS[level], concept=CONCEPT,
        prompts=PROMPTS, template="single", example=EXAMPLE,
        manuals=("bash(1)", "su(1)", "chmod(1)", "man(1)", "rpm(8)", "vim(1)"), requires=("su", "man", "rpm"),
        packages=("bash", "man-db"), diagram={}, **parts,
    )  # fmt: skip


def _task(title, scenario, requirements, skills, setup, reference, checks, hints, **extra):
    return {
        "title": title,
        "scenario": scenario,
        "requirements": tuple(requirements),
        "constraints": tuple(extra.pop("constraints", ())),
        "learning": (title,),
        "skills": tuple(skills),
        "setup": setup,
        "reference": list(reference),
        "checks": tuple(checks),
        "hints": tuple(hints),
        "verify": extra.pop("verify", (("a shell starts", "true"),)),
        **extra,
    }


def _env(user, line, what, key="env"):
    return c.query("login-env", user, f"A login shell of {user} has {what}", line, lambda v: line in v,
                   key=f"{key}:{line}", area="Environment", skills=("shell.env",), concept="login environment",
                   explanation="su - USER -c env shows what a login shell gets.")  # fmt: skip


def _users(*names):
    return {"users": [{"name": n} for n in names]}


def _has(path, line, skill, key=""):
    return c.text_contains(path, line, f"the line '{line}'", key=key or f"has:{line}", area="File content",
                           skills=(skill,))  # fmt: skip


def _env_variable(rng):
    user, value = rng.choice(PEOPLE), rng.choice(("atlas", "borealis", "cirrus", "delta"))
    return _task("A variable for one user", f"{user}'s tools read LAB_PROJECT.",
                 (f"Every login shell of {user} has LAB_PROJECT={value}.",), ("shell.env",), _users(user),
                 (f"echo 'export LAB_PROJECT={value}' | sudo tee -a /home/{user}/.bash_profile",),
                 (_env(user, f"LAB_PROJECT={value}", f"LAB_PROJECT={value}"),),
                 ("Login files set it.", "man bash: INVOCATION.", "export it.", "~/.bash_profile"),
                 wrong=(("only in this shell", (f"export LAB_PROJECT={value}",), ()),))  # fmt: skip


def _env_umask(rng):
    user = rng.choice(PEOPLE)
    mask = rng.choice(("0027", "0077", "0007"))
    return _task("A stricter default", f"{user}'s new files must be more private.",
                 (f"A login shell of {user} has umask {mask}.",), ("shell.env",), _users(user),
                 (f"echo 'umask {mask}' | sudo tee -a /home/{user}/.bash_profile",),
                 (_env(user, f"UMASK={mask}", f"umask {mask}"),),
                 ("umask is a shell setting.", "help umask.", "Put it in a login file.", "umask in ~/.bash_profile"),
                 wrong=(("current shell only", (f"umask {mask}",), ()),))  # fmt: skip


def _env_system(rng):
    a, b = rng.sample(PEOPLE, 2)
    value = rng.choice(("eu", "us", "ap", "af"))
    return _task("A variable for everybody", "All users' scripts need LAB_REGION.",
                 (f"Every user's login shell has LAB_REGION={value} (shown for {a} and {b}).",
                  "Users created later get it too."), ("shell.env",), _users(a, b),
                 (f"echo 'export LAB_REGION={value}' | sudo tee /etc/profile.d/lab-region.sh",),
                 (_env(a, f"LAB_REGION={value}", "the region", key="a"),
                  _env(b, f"LAB_REGION={value}", "the region", key="b"),
                  _has("/etc/profile.d/lab-region.sh", f"export LAB_REGION={value}", "shell.env")),
                 ("There is a directory for system-wide snippets.", "ls /etc/profile.d.", "A .sh file there.",
                  "/etc/profile.d/NAME.sh"), constraints=("Use a file in /etc/profile.d.",),
                 wrong=(("one user only", (f"echo 'export LAB_REGION={value}' | sudo tee -a /home/{a}/.bash_profile",),
                         ()),))  # fmt: skip


def _file(path, content, owner="student"):
    return {"dirs": [{"path": "/srv/app", "owner": "student", "group": "student", "mode": "755"}], "files": [{"path": path, "content": content + "\n", "owner": owner, "group": owner, "mode": "644"}]}  # noqa: E501


def _edit_line(rng):
    port = rng.randrange(3000, 9000)
    path = "/srv/app/app.conf"
    return _task("Change one setting", "A service reads a small configuration file.",
                 (f"In {path} the line must be port={port}.", "Keep the other lines."), ("files.edit",),
                 _file(path, "name=inventory\nport=80\nlog=yes"), (f"sed -i 's/^port=.*/port={port}/' {path}",),
                 (_has(path, f"port={port}", "files.edit"), c.guard(_has(path, "name=inventory", "files.edit"))),
                 ("Edit, do not rewrite.", "vim or sed.", "Only one line changes.", "vim FILE"),
                 wrong=(("overwritten", (f"echo port={port} > {path}",), ("has:name",)),))  # fmt: skip


def _edit_config(rng):
    name = rng.choice(("alpha", "bravo", "charlie", "delta"))
    path = "/srv/app/cluster.conf"
    return _task("Several edits", "A cluster file needs three changes.",
                 (f"In {path}: node={name}, debug=no, and a new last line owner=ops.",), ("files.edit",),
                 _file(path, "node=unnamed\ndebug=yes\nretries=3"),
                 (f"sed -i 's/^node=.*/node={name}/; s/^debug=.*/debug=no/' {path}", f"echo owner=ops >> {path}"),
                 (c.text_is(path, [f"node={name}", "debug=no", "retries=3", "owner=ops"], key="content",
                            area="File content", skills=("files.edit",)),),
                 ("Change two lines and append one.", "vim: i, Esc, :wq.", "o opens a new line below.", "vim FILE"))  # fmt: skip  # noqa: E501


def _edit_repair(rng):
    limit = rng.randrange(100, 900)
    path = "/srv/app/limits.conf"
    return _task("Repair a damaged file", "A file has a wrong value and a line that should be commented out.",
                 (f"In {path}: max={limit}; the line legacy=on must become #legacy=on.",), ("files.edit",),
                 _file(path, "max=1\nlegacy=on\nmin=1"),
                 (f"sed -i 's/^max=.*/max={limit}/; s/^legacy=on/#legacy=on/' {path}",),
                 (c.text_is(path, [f"max={limit}", "#legacy=on", "min=1"], key="content", area="File content",
                            skills=("files.edit",)),),
                 ("A comment starts with #.", "Edit in place.", "Do not delete the line.", "vim FILE"))  # fmt: skip


def _ran_as(title, scenario, user, name, requirement, command, extra_setup=()):
    path = f"/home/{user}/{name}"
    return _task(title, scenario, (requirement,), ("users.switch",), _users(user, *extra_setup), (command,),
                 (c.text_contains(path, user, f"the account name {user}", key="who", area="Result",
                                  skills=("users.switch",)),
                  c.owned(path, user, area="Result", skills=("users.switch",))),
                 ("Become the other user.", "man su, sudo.", "su - NAME or sudo -iu NAME.", "su - NAME"),
                 constraints=("The grader sees who owns the file, not which command you used.",),
                 wrong=(("written as yourself", (f"echo {user} | sudo tee {path}",), ("owner:",)),))  # fmt: skip


def _run_as(rng):
    user = rng.choice(PEOPLE)
    return _ran_as("Work as another user", f"A file must be created by {user}.", user, "whoami.txt",
                   f"{user} owns ~{user}/whoami.txt, which contains the account name.",
                   f"sudo -u {user} sh -c 'id -un > ~/whoami.txt'")  # fmt: skip


def _login_shell(rng):
    user = rng.choice(PEOPLE)
    return _ran_as("Use their environment", f"{user}'s home directory must be recorded from a login shell.", user,
                   "env.txt", f"~{user}/env.txt, owned by {user}, holds the output of echo $USER $HOME.",
                   f"sudo su - {user} -c 'echo $USER $HOME > ~/env.txt'")  # fmt: skip


def _handover(rng):
    a, b = rng.sample(PEOPLE, 2)
    return _ran_as("Switch twice", f"{a} hands a note to {b}, who records its receipt.", b, "received.txt",
                   f"~{b}/received.txt, owned by {b}, contains {b}'s account name.",
                   f"sudo su - {b} -c 'id -un > ~/received.txt'", extra_setup=(a,))  # fmt: skip


def _answer(line_wanted, command, title, scenario, requirement, wrong):
    path = "/home/student/answer.txt"
    return _task(title, scenario, (requirement,), ("docs.share",), {}, (command,),
                 (c.text_contains(path, line_wanted, "what the documentation says", key="answer", area="Answer",
                                  skills=("docs.share",)),),
                 ("Packages ship their documentation.", "rpm -qd PACKAGE.", "Look under /usr/share/doc.",
                  "rpm -qd ; less"), wrong=(("guessed", (f"echo {wrong} > {path}",), ("answer",)),))  # fmt: skip


def _doc_path(rng):
    package, name = rng.choice((("chrony", "chrony.keys.example"), ("tar", "THANKS")))
    return _answer(f"/usr/share/doc/{package}/{name}", f"rpm -qd {package} | grep {name} > /home/student/answer.txt"
                   if package == "chrony" else f"ls /usr/share/doc/{package}/{name} > /home/student/answer.txt",
                   "Find a document", f"The file {name} shipped with {package} is needed.",
                   f"Write the full path of {name} from the {package} documentation into ~/answer.txt.", "unknown")  # fmt: skip  # noqa: E501


def _doc_example(rng):
    path = "/home/student/chrony.keys"
    source = "/usr/share/doc/chrony/chrony.keys.example"
    return _task("Start from the shipped example", "A key file is needed and the package provides an example.",
                 (f"Copy the chrony key example to {path}, unchanged.",), ("docs.share",), {},
                 (f"cp {source} {path}",),
                 (c.text_contains(path, "# This is an example chrony keys file", "the example's first line",
                                  key="answer", area="Answer", skills=("docs.share",)),),
                 ("Examples live with the documentation.", "rpm -qd chrony.", "Copy it.", "cp"),
                 wrong=(("empty file", (f"touch {path}",), ("answer",)),))  # fmt: skip


def _doc_manpage(rng):
    package, page = rng.choice((("chrony", "/usr/share/man/man5/chrony.conf.5.gz"),
                                ("tar", "/usr/share/man/man1/tar.1.gz")))  # fmt: skip
    section = page.split("/")[4]
    return _answer(page, f"rpm -qd {package} | grep {section}/{page.rsplit('/', 1)[1]} > /home/student/answer.txt",
                   "Which file is the manual?", "A colleague wants the manual page file itself.",
                   f"Write the full path of the manual page {page.rsplit('/', 1)[1]} ({package}) into ~/answer.txt.",
                   "manual")  # fmt: skip


def _directory(title, scenario, mode, requirement, command, group_name):
    path = f"/srv/{group_name}"
    setup = {"groups": [group_name], "dirs": [{"path": path, "owner": "root", "group": group_name, "mode": "770"}]}
    return _task(title, scenario, (requirement.format(path=path),), ("perms.special",), setup,
                 (command.format(path=path),),
                 (c.mode_is(path, mode, area="Special bits", skills=("perms.special",)),
                  c.owned(path, group=group_name, area="Ownership", skills=("perms.special",), weight=0)),
                 ("A fourth digit holds the special bits.", "man chmod.", "setgid is 2, sticky is 1.",
                  "chmod 2770 DIR"))  # fmt: skip


def _setgid_dir(rng):
    return _directory("Files inherit the group", "A team directory collects files from several people.", 0o2770,
                      "New files in {path} get the directory's group; members have full access, others none.",
                      "sudo chmod 2770 {path}", rng.choice(("designers", "testers", "writers", "planners")))  # fmt: skip  # noqa: E501


def _sticky_dir(rng):
    return _directory("Only your own files", "Anyone in the group may add files, but not delete other people's.", 0o1770,  # noqa: E501
                      "In {path} members can create files and remove only their own; others have no access.",
                      "sudo chmod 1770 {path}", rng.choice(("dropbox", "intake", "submissions", "scratch")))  # fmt: skip  # noqa: E501


def _shared_spool(rng):
    return _directory("A shared spool", "Both properties are needed at once.", 0o3770,
                      "{path}: new files get its group, members remove only their own, others have no access.",
                      "sudo chmod 3770 {path}", rng.choice(("spool", "exchange", "handoff", "relay")))  # fmt: skip


_BUILD = {
    "env-variable": _env_variable, "edit-line": _edit_line, "run-as": _run_as, "doc-path": _doc_path,
    "setgid-dir": _setgid_dir, "env-umask": _env_umask, "edit-config": _edit_config, "login-shell": _login_shell,
    "doc-example": _doc_example, "sticky-dir": _sticky_dir, "env-system": _env_system, "edit-repair": _edit_repair,
    "handover": _handover, "doc-manpage": _doc_manpage, "shared-spool": _shared_spool,
}  # fmt: skip
