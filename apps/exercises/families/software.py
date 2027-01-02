"""Packages, repositories, Flatpak, scheduled jobs and time sources."""

import random

from .. import checks as c
from .accounts import survives
from .base import Exercise, Prompt, complete_solution, early

KEY = "software"
TITLE = "Software and scheduling"
SCENARIOS = {
    1: ("install", "add-repo", "local-file", "add-remote", "install-app", "user-cron", "one-off", "time-server"),
    2: (
        "with-dependency",
        "update",
        "second-repo",
        "local-pair",
        "remove",
        "move-remote",
        "remove-app",
        "new-timer",
        "system-cron",
        "cancel-job",
        "replace-time",
    ),
    3: (
        "broken-repo",
        "downgrade",
        "replace-legacy",
        "app-setup",
        "broken-timer",
        "broken-cron",
        "reschedule",
        "time-broken",
        "local-upgrade",
        "timer-for-service",
    ),
}

CONCEPT = """A repository is a folder of packages plus metadata, described by a file in /etc/yum.repos.d.
dnf installs from
repositories and resolves dependencies; rpm works on single files and asks nothing. Flatpak applications come
from remotes. cron repeats, at runs once, and systemd timers start a service on a calendar. chrony keeps the
clock from the time sources in /etc/chrony.conf."""

EXAMPLE = """Task: add the repository in /opt/repos/base and install tree.

1. sudo vi /etc/yum.repos.d/base.repo   ([base], name, baseurl=file:///opt/repos/base, gpgcheck=1, gpgkey)
2. dnf repolist
3. sudo dnf install tree"""

PROMPTS = (
    Prompt(
        "gpg",
        "What does gpgcheck=1 protect against?",
        "Installing a package that was not signed by the key you trust, for example one that was altered.",
        ("I mentioned signatures",),
    ),
    Prompt(
        "dnf-rpm",
        "Why install a local file with dnf rather than rpm?",
        "dnf fetches the dependencies from the repositories; rpm only reports that they are missing.",
        ("I mentioned dependencies",),
    ),
    Prompt(
        "cron-at",
        "When would you use at, cron or a systemd timer?",
        "at for once, cron for a repeating command, a timer when the job is a service and needs its logging and order.",
        ("I distinguished once from repeating",),
    ),
)

PREDICTIONS = {
    1: "Before you type: which command will show that it worked?",
    2: "Before you type: what is installed or scheduled now, and what should change?",
    3: "Before you type: find out what is wrong first, and write down your evidence.",
}

WORDS = ("rotate", "sweep", "tally", "digest", "refresh", "verify", "collect", "prune")


def generate(level: int, scenario: str, seed: int) -> Exercise:
    rng = random.Random(f"{KEY}/{level}/{scenario}/{seed}")
    parts = _BUILD[scenario](rng)
    site = rng.choice(("billing", "intranet", "warehouse", "reporting", "staging", "archive", "monitoring", "print"))
    parts["title"] = f"{parts['title']} ({site})"
    parts["scenario"] = f"On the {site} server: {parts['scenario']}"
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
            "dnf(8)",
            "dnf.conf(5)",
            "rpm(8)",
            "flatpak(1)",
            "crontab(5)",
            "at(1)",
            "systemd.timer(5)",
            "chrony.conf(5)",
        ),
        requires=("dnf", "rpm", "flatpak", "crontab", "at", "chronyc"),
        packages=("dnf", "flatpak", "cronie", "at", "chrony"),
        diagram={},
        **parts,
    )


def _task(title, scenario, requirements, skills, steps, reference, checks, hints, **extra):
    return {
        "title": title,
        "scenario": scenario,
        "requirements": tuple(requirements),
        "constraints": tuple(extra.pop("constraints", ())),
        "learning": (title,),
        "skills": tuple(skills),
        "setup": {"steps": [list(s) for s in steps]},
        "reference": list(reference),
        "checks": tuple(checks),
        "hints": tuple(hints),
        "verify": extra.pop("verify", (("the package database answers", "rpm -q rpm"),)),
        **extra,
    }


# --- checks ------------------------------------------------------------------


def _installed(name, version="", **kw):
    want = f"{name} {version}".strip()
    kw.setdefault("skills", ("rpm.manage",))
    return c.query(
        "rpm",
        name,
        f"{want} is installed",
        version or "installed",
        lambda v: v == version if version else bool(v),
        key=f"installed:{name}",
        area="Packages",
        concept="packages",
        explanation="rpm -q shows what is installed and which version.",
        **kw,
    )


def _not_installed(name, **kw):
    kw.setdefault("skills", ("rpm.manage",))
    return c.query(
        "rpm",
        name,
        f"{name} is not installed",
        "not installed",
        lambda v: v == "",
        key=f"removed:{name}",
        area="Packages",
        concept="packages",
        explanation="dnf remove uninstalls a package.",
        **kw,
    )


def _repo(folder, key="", **kw):
    url = f"file:///opt/repos/{folder}"
    return c.query(
        "repos",
        "",
        f"An enabled repository with signature checking uses {url}",
        url,
        lambda v: any(x.split(" ")[1:] in ([url, "1"], [url + "/", "1"]) for x in v),
        key=key or f"repo:{folder}",
        area="Repository files",
        skills=("repo.rpm",),
        concept="repositories",
        explanation="A .repo file needs baseurl, enabled, gpgcheck and the key.",
        **kw,
    )


def _remote(name, yes=True, **kw):
    return c.query(
        "flatpak-remotes",
        "",
        f"The Flatpak remote {name} {'exists' if yes else 'is gone'}",
        name,
        lambda v: any(x.split(" ")[0] == name for x in v) == yes,
        key=f"remote:{name}:{yes}",
        area="Remotes",
        skills=("flatpak.remote",),
        concept="flatpak remotes",
        explanation="flatpak remote-add and remote-delete manage where applications come from.",
        **kw,
    )


def _app(app, yes=True, **kw):
    ident = f"org.rhcsalab.{app}"
    return c.query(
        "flatpaks",
        "",
        f"{ident} is {'installed' if yes else 'not installed'} for the whole system",
        ident,
        lambda v: (ident in v) == yes,
        key=f"app:{app}:{yes}",
        area="Applications",
        skills=("flatpak.manage",),
        concept="flatpak applications",
        explanation="flatpak install and uninstall, with --system for all users.",
        **kw,
    )


def _cron(source, user, line, yes=True, key="", **kw):
    where = f"The crontab of {user}" if source == "crontab" else "A file in /etc/cron.d"
    kw.setdefault("skills", ("sched.cron",))
    return c.query(
        source,
        user if source == "crontab" else "",
        f"{where} {'has' if yes else 'no longer has'}: {line}",
        line,
        lambda v: (line in v) == yes,
        key=key or f"cron:{yes}",
        area="cron",
        concept="cron tables",
        explanation="Five time fields, then (in /etc/cron.d) a user, then the command.",
        **kw,
    )


def _job(command, yes=True, when="04:00:00 2030", key="", **kw):
    return c.query(
        "atq",
        "",
        f"A one-off job {'runs' if yes else 'no longer runs'} '{command}'"
        + (f" at {when[:5]} in {when[-4:]}" if yes else ""),
        command,
        lambda v: any(x.split(" :: ")[-1].endswith(command) and (not yes or when in x) for x in v) == yes,
        key=key or f"at:{yes}",
        area="at",
        skills=("sched.at",),
        concept="one-off jobs",
        explanation="at runs a command once; atq lists and atrm removes jobs.",
        **kw,
    )


def _timer(name, calendar="daily", **kw):
    unit = f"lab-{name}.timer"
    calendar_check = c.query(
        "unitfile",
        unit,
        f"{unit} fires {calendar}",
        calendar,
        lambda v: f"OnCalendar={calendar}" in v,
        key=f"calendar:{name}",
        area="Timer units",
        skills=("sched.timers",),
        concept="systemd timers",
        explanation="A .timer starts the service of the same name.",
    )
    enabled = c.unit_enabled(unit, area="Boot state", skills=("sched.timers",), **kw)
    active = c.unit_active(unit, area="Running state", skills=("sched.timers",))
    return calendar_check, enabled, active, survives(enabled)


def _source(host, yes=True, **kw):
    return c.query(
        "chrony",
        "",
        f"chrony {'uses' if yes else 'no longer uses'} the time server {host}",
        host,
        lambda v: any(x.split(" ")[1] == host and (not yes or "iburst" in x) for x in v) == yes,
        key=f"source:{host}:{yes}",
        area="chrony.conf",
        skills=("time.client",),
        concept="time sources",
        explanation="A 'server NAME iburst' line in /etc/chrony.conf, then restart chronyd.",
        **kw,
    )


def _applied():
    return c.guard(c.query("chrony", "", "chronyd was restarted and runs with this configuration", "applied yes",
                   lambda v: "- applied yes" in v, key="chrony-applied", area="Running state",
                   skills=("time.client",), concept="applying configuration",
                   explanation="A daemon reads its configuration when it starts."))  # fmt: skip


def _repo_command(name, folder):
    key = "lab" if folder == "stockroom" else "distribution"
    text = f"[{name}]\\nname={name}\\nbaseurl=file:///opt/repos/{folder}\\nenabled=1\\ngpgcheck=1\\n"
    return f"printf '{text}gpgkey=file:///opt/repos/RPM-GPG-KEY-{key}\\n' | sudo tee /etc/yum.repos.d/{name}.repo"


# --- packages ----------------------------------------------------------------


def _install(rng):
    package = "stockroom"
    return _task(
        "Install a package",
        "The stockroom tool is needed. Its repository is already configured.",
        (f"Install {package}.",),
        ("rpm.manage",),
        [("repo", "lab", "stockroom", "good")],
        (f"sudo dnf -y install {package}",),
        (_installed(package),),
        ("dnf installs from repositories.", "dnf repolist shows them.", "dnf search finds names.", "dnf install NAME"),
        wrong=(("only searched", ("dnf -q search stockroom",), ()),),
    )


def _add_repo(rng):
    folder = rng.choice(("base", "apps", "stockroom"))
    check = _repo(folder)
    return _task(
        "Add a repository",
        f"Packages are provided in /opt/repos/{folder}, signed with the key next to it.",
        (f"Configure an enabled repository for /opt/repos/{folder} with gpgcheck on.",),
        ("repo.rpm",),
        [],
        (_repo_command("lab-local", folder),),
        (check, survives(check)),
        (
            "Repository files live in /etc/yum.repos.d.",
            "man dnf.conf, [repo] options.",
            "The URL starts with file://.",
            "baseurl, gpgcheck=1, gpgkey",
        ),
    )


def _local_file(rng):
    return _task(
        "Install a package file",
        "A package file has been delivered to /opt/packages. No repository is configured.",
        ("Install the tree package from the file in /opt/packages.",),
        ("rpm.local",),
        [],
        ("sudo dnf -y install /opt/packages/tree-*.rpm",),
        (_installed("tree", skills=("rpm.local",)),),
        (
            "A path can be given instead of a name.",
            "ls /opt/packages",
            "dnf install accepts files.",
            "dnf install /path/file.rpm",
        ),
        alternatives=(("with rpm", ("sudo rpm -i /opt/packages/tree-*.rpm",)),),
        wrong=(("listed only", ("rpm -qlp /opt/packages/tree-*.rpm",), ()),),
    )


def _local_pair(rng):
    return _task(
        "Install two local files that need each other",
        "stockroom-reports was delivered as a file, and it depends on stockroom, also delivered in /opt/packages.",
        ("Install both stockroom and stockroom-reports from the files in /opt/packages.",),
        ("rpm.local", "rpm.manage"),
        [],
        ("sudo dnf -y install /opt/packages/stockroom-*.rpm",),
        (_installed("stockroom", "1.2", skills=("rpm.local",)), _installed("stockroom-reports", skills=("rpm.local",))),
        (
            "One command can take several files.",
            "The dependency is satisfied by the other file.",
            "dnf or rpm -i.",
            "dnf install FILE FILE",
        ),
        alternatives=(("with rpm", ("sudo rpm -i /opt/packages/stockroom-*.rpm",)),),
    )


def _local_upgrade(rng):
    return _task(
        "Upgrade from a file",
        "stockroom 1.0 is installed. Version 1.2 has arrived as a file in /opt/packages; there is no repository.",
        ("Upgrade stockroom to 1.2 using that file.",),
        ("rpm.local", "rpm.update"),
        [("rpm-install", "stockroom-1.0")],
        ("sudo rpm -U /opt/packages/stockroom-1.2-1.noarch.rpm",),
        (_installed("stockroom", "1.2", skills=("rpm.local", "rpm.update")),),
        ("rpm -i refuses a second version.", "man rpm: -U.", "dnf also upgrades from a file.", "rpm -U FILE"),
        alternatives=(("with dnf", ("sudo dnf -y install /opt/packages/stockroom-1.2-1.noarch.rpm",)),),
    )


def _with_dependency(rng):
    return _task(
        "Install with its dependency",
        "Reports are needed. Configure the local package repository and install them.",
        ("Configure a repository for /opt/repos/stockroom.", "Install stockroom-reports."),
        ("repo.rpm", "rpm.manage"),
        [],
        (_repo_command("stock", "stockroom"), "sudo dnf -y install stockroom-reports"),
        (_repo("stockroom"), _installed("stockroom-reports"), _installed("stockroom")),
        (
            "Configure first.",
            "dnf resolves dependencies.",
            "dnf repoquery --requires shows them.",
            "a .repo file, then dnf install",
        ),
    )


def _update(rng):
    return _task(
        "Update a package",
        "stockroom 1.0 is installed and the repository has a newer version.",
        ("Update stockroom to the newest version available.",),
        ("rpm.update",),
        [("rpm-install", "stockroom-1.0"), ("repo", "lab", "stockroom", "good")],
        ("sudo dnf -y update stockroom",),
        (_installed("stockroom", "1.2", skills=("rpm.update",)),),
        (
            "Look at what is installed and what is offered.",
            "dnf list --showduplicates stockroom",
            "dnf update takes a name.",
            "dnf update NAME",
        ),
    )


def _downgrade(rng):
    return _task(
        "Go back a version",
        "stockroom 1.2 has a fault. The team must return to 1.0.",
        ("Downgrade stockroom to version 1.0.",),
        ("rpm.update",),
        [("rpm-install", "stockroom-1.2"), ("repo", "lab", "stockroom", "good")],
        ("sudo dnf -y downgrade stockroom",),
        (_installed("stockroom", "1.0", skills=("rpm.update",)),),
        ("dnf can go back.", "dnf list --showduplicates", "dnf downgrade NAME", "dnf downgrade stockroom"),
        alternatives=(("by version", ("sudo dnf -y install stockroom-1.0",)),),
    )


def _second_repo(rng):
    name = rng.choice(("zip", "units", "bc", "dos2unix"))
    return _task(
        "Two repositories",
        "The base and application repositories of this site are both needed.",
        (
            "Configure repositories for /opt/repos/base and /opt/repos/apps, with signature checking.",
            f"Install {name}.",
        ),
        ("repo.rpm", "rpm.manage"),
        [],
        (_repo_command("site-base", "base"), _repo_command("site-apps", "apps"), f"sudo dnf -y install {name}"),
        (_repo("base"), _repo("apps"), _installed(name)),
        (
            "Each repository has its own section.",
            "dnf repolist",
            "The distribution key signs both.",
            "two [sections], dnf install",
        ),
    )


def _broken_repo(rng):
    return _task(
        "The repository does not work",
        "dnf reports errors for the local repository, and stockroom cannot be installed.",
        ("Repair the repository configuration.", "Install stockroom."),
        ("repo.rpm", "rpm.manage"),
        [("repo", "lab", "stockroom", "broken")],
        ("sudo sed -i 's#stockroom-old#stockroom#' /etc/yum.repos.d/lab.repo", "sudo dnf -y install stockroom"),
        (_repo("stockroom"), _installed("stockroom")),
        (
            "Read the error.",
            "Compare baseurl with ls /opt/repos.",
            "The directory name is wrong.",
            "fix baseurl, dnf install",
        ),
        wrong=(
            (
                "installed the file instead",
                ("sudo dnf -y --disablerepo=lab install /opt/packages/stockroom-1.2-1.noarch.rpm",),
                ("repo:",),
            ),
        ),
    )


def _remove(rng):
    return _task(
        "Remove a package",
        "The old stockroom tool must be removed from this machine.",
        ("Remove stockroom-legacy.", "Keep stockroom installed."),
        ("rpm.manage",),
        [("rpm-install", "stockroom-legacy-0.9", "stockroom-1.2")],
        ("sudo dnf -y remove stockroom-legacy",),
        (_not_installed("stockroom-legacy"), _installed("stockroom", weight=0)),
        ("rpm -qa lists packages.", "man dnf: remove.", "Name only that package.", "dnf remove NAME"),
        wrong=(("removed the wrong one", ("sudo dnf -y remove stockroom",), ("removed:",)),),
    )


def _replace_legacy(rng):
    return _task(
        "Replace a conflicting package",
        "stockroom-reports cannot be installed because an older tool conflicts with it.",
        ("Replace stockroom-legacy with stockroom-reports.",),
        ("rpm.manage", "rpm.update"),
        [("rpm-install", "stockroom-legacy-0.9", "stockroom-1.0"), ("repo", "lab", "stockroom", "good")],
        ("sudo dnf -y remove stockroom-legacy", "sudo dnf -y install stockroom-reports"),
        (
            _not_installed("stockroom-legacy"),
            _installed("stockroom-reports"),
            _installed("stockroom", "1.2", skills=("rpm.update",)),
        ),
        (
            "Read what conflicts.",
            "Remove it, then install.",
            "stockroom is upgraded as a dependency.",
            "dnf swap OLD NEW does both",
        ),
        alternatives=(("swap", ("sudo dnf -y swap stockroom-legacy stockroom-reports",)),),
    )


# --- flatpak -----------------------------------------------------------------

REMOTE_FILE = "/opt/repos/lab-local.flatpakrepo"


def _add_remote(rng):
    name = rng.choice(("lab", "site", "inhouse", "vendor", "tools"))
    check = _remote(name)
    return _task(
        "Add a Flatpak remote",
        f"Applications are published in the file {REMOTE_FILE}.",
        (f"Add it as a system remote named {name}.",),
        ("flatpak.remote",),
        [],
        (f"sudo flatpak remote-add --system {name} {REMOTE_FILE}",),
        (check, survives(check)),
        (
            "Remotes are sources.",
            "man flatpak-remote-add.",
            "--system makes it for everyone.",
            "flatpak remote-add NAME FILE",
        ),
    )


def _install_app(rng):
    app = rng.choice(("Almanac", "Abacus"))
    name = rng.choice(("lab", "site", "inhouse"))
    return _task(
        "Install a Flatpak application",
        f"The remote {name} is configured.",
        (f"Install org.rhcsalab.{app} for all users.",),
        ("flatpak.manage",),
        [("flatpak-remote", name)],
        (f"sudo flatpak install --system -y {name} org.rhcsalab.{app}",),
        (_app(app),),
        (
            "flatpak remote-ls lists what is offered.",
            "man flatpak-install.",
            "Give the remote and the ID.",
            "flatpak install REMOTE APP",
        ),
        wrong=(("only listed", (f"flatpak remote-ls {name}",), ()),),
    )


def _remove_app(rng):
    gone, kept = rng.sample(("Almanac", "Abacus"), 2)
    return _task(
        "Remove one application",
        "One application is no longer licensed.",
        (f"Uninstall org.rhcsalab.{gone}.", f"Keep org.rhcsalab.{kept}."),
        ("flatpak.manage",),
        [
            ("flatpak-remote", "lab"),
            ("flatpak-install", "lab", "org.rhcsalab.Almanac"),
            ("flatpak-install", "lab", "org.rhcsalab.Abacus"),
        ],
        (f"sudo flatpak uninstall --system -y org.rhcsalab.{gone}",),
        (_app(gone, False), _app(kept, weight=0)),
        ("List what is installed.", "man flatpak-uninstall.", "Name the application only.", "flatpak uninstall APP"),
    )


def _move_remote(rng):
    old, new = rng.sample(("legacy", "old-apps", "site", "inhouse", "vendor", "tools"), 2)
    return _task(
        "Rename a remote",
        f"The remote called {old} must be called {new}.",
        (f"A system remote {new} provides the applications from {REMOTE_FILE}.", f"The remote {old} no longer exists."),
        ("flatpak.remote",),
        [("flatpak-remote", old)],
        (f"sudo flatpak remote-add --system {new} {REMOTE_FILE}", f"sudo flatpak remote-delete --system {old}"),
        (_remote(new), _remote(old, False)),
        (
            "List the remotes.",
            "There is no rename: add and delete.",
            "remote-delete removes one.",
            "remote-add NEW ; remote-delete OLD",
        ),
    )


def _app_setup(rng):
    name = rng.choice(("lab", "site", "inhouse", "vendor", "tools"))
    return _task(
        "Set up applications from nothing",
        f"A workstation needs both applications published in {REMOTE_FILE}.",
        (f"Add the system remote {name}.", "Install org.rhcsalab.Almanac and org.rhcsalab.Abacus."),
        ("flatpak.remote", "flatpak.manage"),
        [],
        (
            f"sudo flatpak remote-add --system {name} {REMOTE_FILE}",
            f"sudo flatpak install --system -y {name} org.rhcsalab.Almanac org.rhcsalab.Abacus",
        ),
        (_remote(name), _app("Almanac"), _app("Abacus")),
        ("Remote first.", "Both can be installed at once.", "--system.", "remote-add, then install A B"),
    )


# --- scheduling --------------------------------------------------------------


def _user_cron(rng):
    word, minute, hour = rng.choice(WORDS), rng.randrange(1, 59), rng.randrange(1, 22)
    line = f"{minute} {hour} * * * /usr/bin/logger {word}"
    check = _cron("crontab", "student", line)
    return _task(
        "Schedule a daily job",
        f"A message '{word}' must be logged every day.",
        (f"In student's crontab, run /usr/bin/logger {word} daily at {hour:02d}:{minute:02d}.",),
        ("sched.cron",),
        [],
        (f"echo '{line}' | crontab -",),
        (check, survives(check)),
        (
            "crontab -e edits your table.",
            "man 5 crontab.",
            "Fields: minute hour day month weekday.",
            "M H * * * COMMAND",
        ),
        wrong=(
            ("hour and minute swapped", (f"echo '{hour} {minute} * * * /usr/bin/logger {word}' | crontab -",), ())
            if hour != minute
            else ("every minute", (f"echo '* * * * * /usr/bin/logger {word}' | crontab -",), ()),
        ),
    )


def _system_cron(rng):
    word, step = rng.choice(WORDS), rng.choice((5, 10, 15, 20, 30))
    line = f"*/{step} * * * * root /usr/bin/logger {word}"
    check = _cron("cron-d", "", line)
    return _task(
        "A system job",
        "The job belongs to the system, not to a person.",
        (f"Using a file in /etc/cron.d, run /usr/bin/logger {word} as root every {step} minutes.",),
        ("sched.cron",),
        [],
        (f"echo '{line}' | sudo tee /etc/cron.d/{word}",),
        (check, survives(check)),
        ("Files in /etc/cron.d have a user field.", "man 5 crontab.", "*/N means every N.", "*/N * * * * root COMMAND"),
    )


def _broken_cron(rng):
    word, hour = rng.choice(WORDS), rng.randrange(1, 12)
    wrong = f"* {hour} * * * /usr/bin/logger {word}"
    right = f"0 {hour} * * * /usr/bin/logger {word}"
    return _task(
        "A job runs far too often",
        f"'{word}' should be logged once a day at {hour:02d}:00, but appears sixty times.",
        (f"student's job runs once a day at {hour:02d}:00.",),
        ("sched.cron",),
        [("cron", "student", f"* {hour} * * *", word)],
        (f"echo '{right}' | crontab -",),
        (_cron("crontab", "student", right), _cron("crontab", "student", wrong, False, key="cron:old")),
        ("crontab -l shows the table.", "The first field is the minute.", "An asterisk means every one.", "0 H * * *"),
    )


def _one_off(rng):
    word = rng.choice(WORDS)
    command = f"/usr/bin/logger {word}"
    check = _job(command)
    return _task(
        "Run something once, later",
        "A one-time task is planned for a maintenance window.",
        (f"As root, schedule {command} once at 04:00 on 1 January 2030.",),
        ("sched.at",),
        [],
        (f"echo '{command}' | sudo at 04:00 2030-01-01",),
        (check, survives(check)),
        (
            "cron repeats; something else runs once.",
            "man at.",
            "at reads the command from input.",
            "echo CMD | at TIME DATE",
        ),
        wrong=(("wrong time", (f"echo '{command}' | sudo at 16:00 2030-01-01",), ()),),
    )


def _cancel_job(rng):
    word, other = rng.sample(WORDS, 2)
    return _task(
        "Cancel a planned job",
        f"Two one-off jobs are queued. The one logging '{word}' must not run.",
        (f"Remove the job that logs {word}.", "Keep the other job."),
        ("sched.at",),
        [("at", word), ("at", other)],
        (
            f"sudo atrm $(sudo atq | awk '{{print $1}}' | while read j; do sudo at -c $j | grep -q 'logger {word}$' && echo $j; done)",  # noqa: E501
        ),
        (_job(f"/usr/bin/logger {word}", False), _job(f"/usr/bin/logger {other}", key="at:kept", weight=0)),
        ("atq lists jobs.", "at -c JOB shows what one does.", "atrm removes by number.", "atq ; at -c N ; atrm N"),
        wrong=(("removed everything", ("sudo atrm $(sudo atq | awk '{print $1}')",), ("at:kept",)),),
    )


def _reschedule(rng):
    word = rng.choice(WORDS)
    command = f"/usr/bin/logger {word}"
    return _task(
        "Move a planned job",
        f"The one-off job logging '{word}' is set for 04:00 on 1 January 2030. It must run at 22:30 that day instead.",
        (f"Exactly one job runs {command}, at 22:30 on 1 January 2030.",),
        ("sched.at",),
        [("at", word)],
        ("sudo atrm $(sudo atq | awk '{print $1}')", f"echo '{command}' | sudo at 22:30 2030-01-01"),
        (
            _job(command, when="22:30:00 2030"),
            c.query(
                "atq",
                "",
                "There is no second copy of the job",
                "one job",
                lambda v: len(v) == 1,
                key="at:one",
                area="at",
                skills=("sched.at",),
                concept="one-off jobs",
                explanation="Remove the old job with atrm.",
                weight=0,
            ),
        ),
        ("A job cannot be edited.", "Remove it and make a new one.", "atq gives the number.", "atrm N ; at TIME DATE"),
    )


def _new_timer(rng):
    name = rng.choice(WORDS)
    calendar = rng.choice(("daily", "hourly", "weekly"))
    text = f"[Timer]\\nOnCalendar={calendar}\\n[Install]\\nWantedBy=timers.target\\n"
    return _task(
        "Create a timer",
        f"The service lab-{name}.service exists and must run {calendar}.",
        (f"Create lab-{name}.timer with OnCalendar={calendar}.", "Enable and start the timer."),
        ("sched.timers",),
        [("timer", name, "service-only")],
        (
            f"printf '{text}' | sudo tee /etc/systemd/system/lab-{name}.timer",
            "sudo systemctl daemon-reload",
            f"sudo systemctl enable --now lab-{name}.timer",
        ),
        _timer(name, calendar),
        (
            "A timer has the service's name.",
            "man systemd.timer.",
            "Enable the timer, not the service.",
            "[Timer] OnCalendar= and [Install] WantedBy=timers.target",
        ),
    )


def _timer_for_service(rng):
    name = rng.choice(WORDS)
    minute = rng.choice((10, 20, 30, 40, 50))
    calendar = f"*:0/{minute}"
    text = f"[Timer]\\nOnCalendar={calendar}\\n[Install]\\nWantedBy=timers.target\\n"
    return _task(
        "A timer every few minutes",
        f"lab-{name}.service must run every {minute} minutes.",
        (f"Create, enable and start lab-{name}.timer with OnCalendar={calendar}.",),
        ("sched.timers",),
        [("timer", name, "service-only")],
        (
            f"printf '{text}' | sudo tee /etc/systemd/system/lab-{name}.timer",
            "sudo systemctl daemon-reload",
            f"sudo systemctl enable --now lab-{name}.timer",
        ),
        _timer(name, calendar),
        (
            "Calendar expressions have a repetition syntax.",
            "man systemd.time.",
            "systemd-analyze calendar checks one.",
            "*:0/N is every N minutes",
        ),
    )


def _broken_timer(rng):
    name = rng.choice(WORDS)
    return _task(
        "The timer never fires",
        f"lab-{name}.timer should run daily, but it cannot be started.",
        (f"lab-{name}.timer fires daily, is active and starts at boot.",),
        ("sched.timers",),
        [("timer", name, "broken")],
        (
            f"sudo sed -i 's/OnCalendar=.*/OnCalendar=daily/' /etc/systemd/system/lab-{name}.timer",
            "sudo systemctl daemon-reload",
            f"sudo systemctl enable --now lab-{name}.timer",
        ),
        _timer(name),
        (
            "systemctl status shows why.",
            "Check the OnCalendar value.",
            "daemon-reload after the fix.",
            "OnCalendar=daily ; enable --now",
        ),
    )


# --- time --------------------------------------------------------------------


def _add_source(host):
    return (f"echo 'server {host} iburst' | sudo tee -a /etc/chrony.conf", "sudo systemctl restart chronyd")


def _time_server(rng):
    host = f"ntp{rng.randrange(1, 9)}.lab.example"
    check = _source(host)
    return _task(
        "Use a time server",
        "This network has its own time server.",
        (f"Configure chrony to use {host} with iburst.",),
        ("time.client",),
        [],
        _add_source(host),
        (check, _applied(), survives(check)),
        (
            "chrony has one main configuration file.",
            "man chrony.conf: server.",
            "Restart chronyd afterwards.",
            "server NAME iburst",
        ),
    )


def _replace_time(rng):
    host = f"time{rng.randrange(1, 9)}.lab.example"
    return _task(
        "Change the time source",
        "The old time source ntp.invalid.example is being retired.",
        (f"Use {host} with iburst.", "Remove ntp.invalid.example."),
        ("time.client",),
        [("chrony", "wrong")],
        ("sudo sed -i '/ntp.invalid.example/d' /etc/chrony.conf", *_add_source(host)),
        (_source(host), _source("ntp.invalid.example", False), _applied()),
        ("Edit the existing line.", "chronyc sources shows what is used.", "Restart chronyd.", "server NAME iburst"),
    )


def _time_broken(rng):
    host = f"clock{rng.randrange(1, 9)}.lab.example"
    enabled = c.unit_enabled("chronyd.service", area="Boot state", skills=("time.client",))
    return _task(
        "The clock is never set",
        "This machine has no time source, and the time service is off.",
        (f"chrony uses {host} with iburst.", "chronyd runs and starts at boot."),
        ("time.client",),
        [("chrony", "none"), ("disable", "chronyd.service"), ("stop", "chronyd.service")],
        (f"echo 'server {host} iburst' | sudo tee -a /etc/chrony.conf", "sudo systemctl enable --now chronyd"),
        (
            _source(host),
            _applied(),
            enabled,
            c.unit_active("chronyd.service", area="Running state", skills=("time.client",)),
            survives(enabled),
        ),
        (
            "Check configuration and service.",
            "chronyc sources ; systemctl status chronyd",
            "Both need a change.",
            "add server line, enable --now",
        ),
    )


_BUILD = {
    "install": _install,
    "add-repo": _add_repo,
    "local-file": _local_file,
    "add-remote": _add_remote,
    "install-app": _install_app,
    "user-cron": _user_cron,
    "one-off": _one_off,
    "time-server": _time_server,
    "with-dependency": _with_dependency,
    "update": _update,
    "second-repo": _second_repo,
    "local-pair": _local_pair,
    "remove": _remove,
    "move-remote": _move_remote,
    "remove-app": _remove_app,
    "new-timer": _new_timer,
    "system-cron": _system_cron,
    "cancel-job": _cancel_job,
    "replace-time": _replace_time,
    "broken-repo": _broken_repo,
    "downgrade": _downgrade,
    "replace-legacy": _replace_legacy,
    "app-setup": _app_setup,
    "broken-timer": _broken_timer,
    "broken-cron": _broken_cron,
    "reschedule": _reschedule,
    "time-broken": _time_broken,
    "local-upgrade": _local_upgrade,
    "timer-for-service": _timer_for_service,
}
