"""Services, processes, tuning, logs, boot targets and kernel arguments."""

import random

from .. import checks as c
from .base import Exercise, Prompt, complete_solution, early

KEY = "running"
TITLE = "Running systems"
SCENARIOS = {
    1: ("start-service", "stop-service", "default-target", "tuned-set", "kill-process", "keep-journal", "start-niced"),
    2: (
        "write-unit",
        "mask-service",
        "renice",
        "recommended-profile",
        "journal-extract",
        "syslog-rule",
        "kernel-arg",
        "add-wants",
        "stop-politely",
        "graphical-default",
        "journal-limit",
        "time-service",
        "timer-requires",
        "syslog-errors",
        "kernel-arg-change",
    ),
    3: (
        "broken-service",
        "service-order",
        "runaway",
        "profile-drift",
        "syslog-broken",
        "kernel-arg-remove",
        "journal-volatile",
        "log-search",
        "unit-override",
        "boot-ready",
        "server-mode",
    ),
}

SITES = ("billing", "intranet", "warehouse", "reporting", "staging", "archive", "monitoring", "print")

CONCEPT = """systemd starts and supervises units. `systemctl start` acts now; `systemctl enable` decides about boot.
A unit file says what to run; drop-ins in /etc/systemd/system/UNIT.d/ change it without editing the original.
The journal collects messages; rsyslog writes the classic files in /var/log. A process has a nice value that
weights its share of the CPU, and reacts to signals."""

EXAMPLE = """Task: make lab-report.service run now and at every boot.

1. systemctl status lab-report.service      (what is it doing now?)
2. sudo systemctl enable --now lab-report.service
3. systemctl is-active lab-report.service; systemctl is-enabled lab-report.service"""

PROMPTS = (
    Prompt(
        "enable",
        "What is the difference between starting and enabling a service?",
        "Start runs it now. Enable arranges for it to start at boot. One does not imply the other.",
        ("I said start is about now", "I said enable is about boot"),
    ),
    Prompt(
        "signals",
        "Why send TERM before KILL?",
        "TERM lets the program clean up and exit; KILL stops it at once with no chance to save.",
        ("I mentioned clean-up",),
    ),
    Prompt(
        "journal",
        "Why can the journal be empty of yesterday's messages after a reboot?",
        "Without /var/log/journal or Storage=persistent it is kept in memory only.",
        ("I mentioned persistent storage",),
    ),
)

PREDICTIONS = {
    1: "Before you type: what should the system report afterwards, and which command shows it?",
    2: "Before you type: which change must survive a reboot?",
    3: "Before you type: gather evidence first. What is the system doing now, and why?",
}


def survives(check):
    from .accounts import survives as again

    return again(check)


def generate(level: int, scenario: str, seed: int) -> Exercise:
    rng = random.Random(f"{KEY}/{level}/{scenario}/{seed}")
    parts = _BUILD[scenario](rng)
    site = rng.choice(SITES)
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
            "systemctl(1)",
            "systemd.unit(5)",
            "systemd.service(5)",
            "journalctl(1)",
            "journald.conf(5)",
            "rsyslog.conf(5)",
            "kill(1)",
            "nice(1)",
            "renice(1)",
            "tuned-adm(8)",
            "grubby(8)",
        ),
        requires=("systemctl", "journalctl", "tuned-adm", "grubby"),
        packages=("systemd", "tuned", "rsyslog"),
        diagram={},
        **parts,
    )


def S(*steps):
    return {"steps": [list(s) for s in steps]}


def _active(unit, yes=True, skills=("services.control",), **kw):
    return c.unit_active(unit, yes, area="Running state", skills=skills, **kw)


def _boot(unit, state="enabled", skills=("services.enable",), **kw):
    return c.unit_enabled(unit, state, area="Boot state", skills=skills, **kw)


def _task(title, scenario, requirements, skills, setup, reference, checks, hints, constraints=(), **extra):
    return {
        "title": title,
        "scenario": scenario,
        "requirements": tuple(requirements),
        "constraints": tuple(constraints),
        "learning": extra.pop("learning", (title,)),
        "skills": tuple(skills),
        "setup": setup,
        "reference": list(reference),
        "checks": tuple(checks),
        "hints": tuple(hints),
        "verify": extra.pop("verify", (("system state", "systemctl is-system-running | grep -Eq 'running|degraded'"),)),
        **extra,
    }


def _start_service(rng):
    unit = "lab-report.service"
    checks = (_active(unit, skills=("services.control", "services.status")), _boot(unit))
    return _task(
        "Run a service now and at boot",
        f"The service {unit} is installed but not in use.",
        (f"{unit} is running.", f"{unit} starts at every boot."),
        ("services.control", "services.enable", "services.status"),
        S(("service", unit, "good")),
        (f"sudo systemctl enable --now {unit}",),
        (*checks, survives(checks[0])),
        (
            "Two different things are asked.",
            "man systemctl: start, enable.",
            "--now combines them.",
            "systemctl enable --now UNIT",
        ),
        wrong=(("only started", (f"sudo systemctl start {unit}",), ("enabled:",)),),
        alternatives=(("two commands", (f"sudo systemctl start {unit}", f"sudo systemctl enable {unit}")),),
    )


def _stop_service(rng):
    unit = "chronyd.service"
    checks = (
        _active(unit, False, skills=("services.control", "services.network")),
        _boot(unit, "disabled", skills=("services.enable", "services.network")),
    )
    return _task(
        "Turn off a network service",
        "This machine must not keep time from the network any more.",
        ("chronyd is stopped.", "chronyd does not start at boot."),
        ("services.control", "services.enable", "services.network"),
        {},
        (f"sudo systemctl disable --now {unit}",),
        (*checks, survives(checks[0])),
        (
            "Stopping is not disabling.",
            "man systemctl: disable.",
            "--now works with disable too.",
            "systemctl disable --now UNIT",
        ),
        wrong=(("only stopped", (f"sudo systemctl stop {unit}",), ("disabled:",)),),
    )


def _target(value, setup, title, scenario):
    check = c.query(
        "target",
        "",
        f"The default target is {value}.target",
        f"{value}.target",
        lambda v: v == f"{value}.target",
        area="Default target",
        skills=("boot.target_default",),
        concept="boot targets",
        explanation="The default target is a link that systemd follows at boot.",
    )
    return _task(
        title,
        scenario,
        (f"The machine boots into {value}.target by default.",),
        ("boot.target_default",),
        setup,
        (f"sudo systemctl set-default {value}.target",),
        (check, survives(check)),
        (
            "A target is a group of units.",
            "man systemctl: get-default.",
            "set-default changes the link.",
            "systemctl set-default NAME.target",
        ),
        wrong=(("only isolated now", ("sudo systemctl isolate multi-user.target",), ()),),
    )


def _default_target(rng):
    return _target(
        "multi-user",
        S(("target", "graphical")),
        "Boot without a desktop",
        "This server is set to start a graphical desktop it does not need.",
    )


def _graphical_default(rng):
    return _target("graphical", {}, "Boot into the graphical target", "This machine will be used as a workstation.")


def _tuned_check(profile):
    return c.query(
        "tuned",
        "",
        f"The active tuning profile is {profile}",
        profile,
        lambda v: v == profile,
        area="Tuning profile",
        skills=("tuned.profiles",),
        concept="tuned profiles",
        explanation="tuned-adm profile switches a set of kernel settings and remembers it.",
    )


def _tuned(title, scenario, profile, setup, requirement, wrong_profile="balanced"):
    check = _tuned_check(profile)
    return _task(
        title,
        scenario,
        (requirement,),
        ("tuned.profiles",),
        setup,
        (f"sudo tuned-adm profile {profile}",),
        (check, survives(check)),
        (
            "tuned manages profiles.",
            "tuned-adm list shows them.",
            "tuned-adm active shows the current one.",
            "tuned-adm profile NAME",
        ),
        wrong=(("another profile", (f"sudo tuned-adm profile {wrong_profile}",), ()),),
    )


def _tuned_set(rng):
    return _tuned(
        "Choose a tuning profile",
        "A batch server should favour throughput.",
        "throughput-performance",
        {},
        "Make throughput-performance the active profile.",
    )


def _recommended_profile(rng):
    return _tuned(
        "Use the recommended profile",
        "Someone set this virtual machine to a power-saving profile.",
        "virtual-guest",
        S(("tuned", "powersave")),
        "Make the profile that tuned recommends for this machine the active one.",
    )


def _profile_drift(rng):
    service = _active("tuned.service", skills=("services.control", "services.status"))
    enabled = _boot("tuned.service")
    check = _tuned_check("virtual-guest")
    return _task(
        "Tuning is not applied",
        "Monitoring reports that no tuning is in effect, and tuning was lost after a restart.",
        ("The tuned service runs and starts at boot.", "The recommended profile is active."),
        ("tuned.profiles", "services.control", "services.enable", "services.status"),
        S(("tuned", "powersave"), ("disable", "tuned.service"), ("stop", "tuned.service")),
        ("sudo systemctl enable --now tuned.service", "sudo tuned-adm profile virtual-guest"),
        (service, enabled, check, survives(check)),
        (
            "Look at the service first.",
            "systemctl status tuned",
            "Then tuned-adm recommend.",
            "enable --now, then profile.",
        ),
        wrong=(("not enabled", ("sudo systemctl start tuned", "sudo tuned-adm profile virtual-guest"), ("enabled:",)),),
    )


def _gone(marker, **meta):
    return c.query(
        "proc",
        marker,
        f"No process {marker} is running",
        "none",
        lambda v: not v,
        key=f"gone:{marker}",
        area="Signals",
        skills=("proc.inspect", "proc.signals"),
        concept="signals",
        explanation="kill sends a signal to a PID; pkill and pgrep select by name.",
        **meta,
    )


def _kept(marker):
    return c.query(
        "proc",
        marker,
        f"The process {marker} is still running",
        "running",
        lambda v: bool(v),
        key=f"kept:{marker}",
        area="Precision",
        skills=("proc.inspect",),
        concept="processes",
        explanation="Check which process you are about to signal.",
        weight=0,
    )


def _nice(marker, value, **meta):
    return c.query(
        "proc",
        marker,
        f"{marker} runs with nice value {value}",
        str(value),
        lambda v: v == [str(value)],
        key=f"nice:{marker}",
        area="Priority",
        skills=("proc.inspect", "proc.priority"),
        concept="process priority",
        explanation="renice changes the nice value of a running process.",
        **meta,
    )


def _kill_process(rng):
    return _task(
        "Stop a process",
        "A leftover process called stale-sync is still running.",
        ("Stop the process stale-sync.",),
        ("proc.inspect", "proc.signals"),
        S(("process", "stale-sync", "0"), ("process", "billing", "0")),
        ("sudo pkill -f '^stale-sync '",),
        (_gone("stale-sync"), _kept("billing")),
        ("Find it first.", "ps -ef or pgrep -af.", "kill takes a PID, pkill a pattern.", "pkill -f PATTERN"),
        constraints=("Leave other processes running.",),
        wrong=(("the other one", ("sudo pkill -f '^billing '",), ("gone:",)),),
    )


def _stop_politely(rng):
    return _task(
        "Ask a process to finish",
        "The worker nightly-job must end cleanly so the next run can start.",
        ("End the process nightly-job with a normal termination signal.",),
        ("proc.inspect", "proc.signals"),
        S(("process", "nightly-job", "5"), ("process", "billing", "0")),
        ("sudo pkill -TERM -f '^nightly-job '",),
        (_gone("nightly-job"), _kept("billing")),
        ("TERM is the polite request.", "man kill: signals.", "pgrep -af shows the PID.", "kill -TERM PID"),
        wrong=(("nothing signalled", ("pgrep -af nightly-job",), ()),),
    )


def _start_niced(rng):
    value = rng.choice((5, 8, 10, 12, 15))
    check = _nice("reindex", value)
    return _task(
        "Start a job at low priority",
        "A re-indexing job must not slow other work.",
        (
            f"Start 'sleep 3600' under the process name reindex with nice value {value}, and leave it running.",
            f"Use: nice -n {value} bash -c 'exec -a reindex sleep 3600' in the background.",
        ),
        ("proc.priority", "proc.inspect"),
        {},
        (f"nohup nice -n {value} bash -c 'exec -a reindex sleep 3600' >/dev/null 2>&1 &",),
        (check,),
        ("nice sets the value at start.", "man nice.", "& runs it in the background.", "nohup nice -n 10 CMD &"),
        wrong=(("normal priority", ("nohup bash -c 'exec -a reindex sleep 3600' >/dev/null 2>&1 &",), ()),),
        verify=(("running", "pgrep -f '^reindex ' >/dev/null"),),
    )


def _renice(rng):
    value = rng.choice((7, 10, 13, 15, 19))
    check = _nice("report-gen", value)
    return _task(
        "Lower a running job's priority",
        "report-gen competes with interactive work. It must keep running.",
        (f"Give the running process report-gen the nice value {value}.",),
        ("proc.inspect", "proc.priority"),
        S(("process", "report-gen", "0")),
        (f"sudo renice -n {value} -p $(pgrep -f '^report-gen ')",),
        (check,),
        ("Do not restart it.", "man renice.", "pgrep gives the PID.", "renice -n VALUE -p PID"),
        wrong=(("killed instead", ("sudo pkill -f '^report-gen '",), ("nice:",)),),
    )


def _runaway(rng):
    value = rng.choice((5, 8, 10, 12))
    return _task(
        "Two jobs, two treatments",
        "cruncher is a runaway that must stop. indexer is wanted, but is hogging priority.",
        ("Stop cruncher.", f"Set indexer's nice value to {value} and keep it running."),
        ("proc.inspect", "proc.signals", "proc.priority"),
        S(("process", "cruncher", "-5"), ("process", "indexer", "-10")),
        ("sudo pkill -f '^cruncher '", f"sudo renice -n {value} -p $(pgrep -f '^indexer ')"),
        (_gone("cruncher"), _nice("indexer", value)),
        (
            "List both with their nice values.",
            "ps -eo pid,ni,args",
            "Only one is to be stopped.",
            "pkill, then renice.",
        ),
        wrong=(("stopped both", ("sudo pkill -f '^cruncher '", "sudo pkill -f '^indexer '"), ("nice:",)),),
    )


def _journal_disk(**meta):
    return c.query(
        "journal-disk",
        "",
        "The journal is written to disk",
        "files under /var/log/journal",
        lambda v: v == "yes",
        area="Persistence",
        skills=("logs.persist", "logs.journal"),
        concept="persistent journal",
        explanation="journald writes to /var/log/journal when it exists and Storage allows it.",
        **meta,
    )


def _keep_journal(rng):
    check = _journal_disk()
    return _task(
        "Keep logs across reboots",
        "After a crash there was nothing to read: the journal lives in memory.",
        ("Make the system journal persistent.",),
        ("logs.persist", "logs.journal"),
        {},
        (
            "sudo mkdir -p /etc/systemd/journald.conf.d",
            "printf '[Journal]\\nStorage=persistent\\n' | sudo tee /etc/systemd/journald.conf.d/persist.conf",
            "sudo systemctl restart systemd-journald",
            "sudo journalctl --flush",
        ),
        (check, survives(check)),
        (
            "journald has a Storage setting.",
            "man journald.conf.",
            "Restart journald, then flush.",
            "Create /var/log/journal or set Storage=persistent.",
        ),
        wrong=(("no restart or directory", ("sudo mkdir -p /etc/systemd/journald.conf.d",), ()),),
        alternatives=(("make the directory", ("sudo mkdir -p /var/log/journal", "sudo journalctl --flush")),),
    )


def _journal_limit(rng):
    limit = rng.choice((100, 150, 200, 300, 500))
    size = c.query(
        "journal-conf",
        "SystemMaxUse",
        f"SystemMaxUse is {limit}M",
        f"{limit}M",
        lambda v: v == f"{limit}M",
        area="journald.conf",
        skills=("logs.persist",),
        concept="journal size",
        explanation="A drop-in in journald.conf.d overrides the defaults.",
    )
    disk = _journal_disk()
    return _task(
        "Limit the journal",
        f"The journal must survive reboots but never use more than {limit} MB.",
        ("Make the journal persistent.", f"Limit it to {limit}M with SystemMaxUse."),
        ("logs.persist", "logs.journal"),
        {},
        (
            "sudo mkdir -p /etc/systemd/journald.conf.d",
            f"printf '[Journal]\\nStorage=persistent\\nSystemMaxUse={limit}M\\n' | sudo tee /etc/systemd/journald.conf.d/size.conf",  # noqa: E501
            "sudo systemctl restart systemd-journald",
            "sudo journalctl --flush",
        ),
        (disk, size, survives(size)),
        (
            "Two settings in one drop-in.",
            "man journald.conf.",
            "The section is [Journal].",
            f"Storage=persistent and SystemMaxUse={limit}M",
        ),
    )


def _journal_volatile(rng):
    disk = _journal_disk()
    conf = c.query(
        "journal-conf",
        "Storage",
        "Storage is no longer volatile",
        "persistent or auto",
        lambda v: v in ("persistent", "auto"),
        area="journald.conf",
        skills=("logs.persist",),
        concept="journal storage",
        explanation="Storage=volatile keeps the journal in memory only.",
    )
    return _task(
        "Logs vanish at every reboot",
        "Persistence was configured once, but old messages keep disappearing.",
        ("Find the setting that prevents it and make the journal persistent.",),
        ("logs.persist", "logs.journal"),
        S(("journald", "Storage", "volatile")),
        (
            "sudo sed -i 's/volatile/persistent/' /etc/systemd/journald.conf.d/50-lab.conf",
            "sudo systemctl restart systemd-journald",
            "sudo journalctl --flush",
        ),
        (disk, conf, survives(disk)),
        (
            "A setting somewhere overrides the default.",
            "systemd-analyze cat-config systemd/journald.conf",
            "Look in journald.conf.d.",
            "Change Storage and restart journald.",
        ),
        wrong=(("directory only", ("sudo mkdir -p /var/log/journal",), ("journal-conf:",)),),
    )


def _journal_extract(rng):
    path = "/srv/audit/found.txt"
    lines = ["payment refused code 41", "payment refused code 77"]
    checks = tuple(
        c.text_contains(
            path, line, f"the line '{line}'", key=f"has:{n}", area="journalctl", skills=("logs.journal", "logs.files")
        )
        for n, line in enumerate(lines)
    )
    return _task(
        "Extract messages from the journal",
        "An auditor wants the refused payments logged under the tag paygate.",
        (f"Write the refused payment messages of the identifier paygate to {path}.",),
        ("logs.journal", "logs.files"),
        {
            "dirs": [{"path": "/srv/audit", "owner": "student", "group": "student", "mode": "0755"}],
            **S(
                ("logger", "paygate", lines[0]),
                ("logger", "paygate", "payment accepted code 10"),
                ("logger", "paygate", lines[1]),
            ),
        },
        (f"sudo journalctl -t paygate -o cat | grep refused > {path}",),
        checks,
        (
            "The journal can be filtered.",
            "man journalctl: -t, -u, -p.",
            "-o cat prints the message only.",
            "journalctl -t TAG | grep WORD > FILE",
        ),
        wrong=(("empty file", (f"touch {path}",), ()),),
    )


def _log_search(rng):
    path = "/srv/audit/errors.txt"
    lines = ["disk sda3 failing", "fan two stopped"]
    checks = tuple(
        c.text_contains(
            path,
            line,
            f"the line '{line}'",
            key=f"has:{n}",
            area="Finding messages",
            skills=("logs.journal", "logs.files"),
        )
        for n, line in enumerate(lines)
    )
    return _task(
        "What went wrong?",
        "The identifier hwmon logged several messages. Some were errors.",
        (f"Collect every message of hwmon that mentions 'failing' or 'stopped' into {path}.",),
        ("logs.files", "logs.journal"),
        {
            "dirs": [{"path": "/srv/audit", "owner": "student", "group": "student", "mode": "0755"}],
            **S(
                ("logger", "hwmon", lines[0]), ("logger", "hwmon", "temperature normal"), ("logger", "hwmon", lines[1])
            ),
        },
        (f"sudo grep -hE 'hwmon.*(failing|stopped)' /var/log/messages > {path}",),
        checks,
        (
            "The messages are in two places.",
            "/var/log/messages or journalctl.",
            "grep -E takes alternatives.",
            "grep -E 'a|b' FILE > OUT",
        ),
        alternatives=(("with journalctl", (f"sudo journalctl -t hwmon -o cat | grep -E 'failing|stopped' > {path}",)),),
        wrong=(("one word only", (f"sudo grep -h 'hwmon.*failing' /var/log/messages > {path}",), ()),),
    )


def _syslog(facility, path, **meta):
    return c.query(
        "syslog",
        facility,
        f"Messages of {facility} reach {path}",
        path,
        lambda v: path in v,
        area="rsyslog rules",
        skills=("logs.rsyslog", "logs.files"),
        concept="rsyslog rules",
        explanation="A rule is a selector facility.priority and a file; restart rsyslog after editing.",
        **meta,
    )


def _syslog_rule(rng):
    path = "/var/log/lab-app.log"
    check = _syslog("local3", path)
    return _task(
        "Send an application's messages to its own file",
        "An application logs with the facility local3.",
        (f"All local3 messages of priority info and above are written to {path}.",),
        ("logs.rsyslog", "logs.files"),
        {},
        (f"echo 'local3.info {path}' | sudo tee /etc/rsyslog.d/app.conf", "sudo systemctl restart rsyslog"),
        (check, survives(check)),
        ("rsyslog reads /etc/rsyslog.d.", "man rsyslog.conf: selectors.", "Test with logger -p.", "local3.info FILE"),
        wrong=(("not restarted", (f"echo 'local3.info {path}' | sudo tee /etc/rsyslog.d/app.conf",), ()),),
    )


def _syslog_broken(rng):
    path = "/var/log/lab-shop.log"
    check = _syslog("local5", path)
    return _task(
        "Messages do not arrive",
        f"The shop application logs with local5.info, but {path} stays empty.",
        (f"local5 messages of priority info reach {path}.",),
        ("logs.rsyslog", "logs.files"),
        S(("rsyslog-broken", "local5", "shop")),
        ("sudo sed -i 's/local5.crit/local5.info/' /etc/rsyslog.d/lab-shop.conf", "sudo systemctl restart rsyslog"),
        (check, survives(check)),
        (
            "Reproduce with logger.",
            "Read the rule in /etc/rsyslog.d.",
            "A priority means that level and above.",
            "Lower the priority and restart rsyslog.",
        ),
    )


def _kargs(present, name):
    word = "has" if present else "does not have"
    return c.query(
        "kargs",
        "",
        f"The default boot entry {word} {name}=1",
        f"{name}=1",
        lambda v: (f"{name}=1" in v) == present,
        area="Boot loader",
        skills=("boot.loader",),
        concept="kernel arguments",
        explanation="grubby edits the boot entries; the change applies at boot.",
    )


def _kernel_arg(rng):
    check = _kargs(True, "audit_trace")
    return _task(
        "Add a kernel argument",
        "Support asks for tracing from boot.",
        ("Add the kernel argument audit_trace=1 to the default boot entry.",),
        ("boot.loader",),
        {},
        ("sudo grubby --update-kernel=DEFAULT --args=audit_trace=1",),
        (check, survives(check)),
        (
            "Boot entries are managed with a tool.",
            "man grubby.",
            "--update-kernel and --args.",
            "grubby --update-kernel=DEFAULT --args=NAME=VALUE",
        ),
    )


def _kernel_arg_remove(rng):
    check = _kargs(False, "slow_probe")
    return _task(
        "Remove a kernel argument",
        "An old debugging argument, slow_probe=1, is still applied at every boot.",
        ("Remove slow_probe from the default boot entry.",),
        ("boot.loader",),
        S(("karg", "slow_probe")),
        ("sudo grubby --update-kernel=ALL --remove-args=slow_probe",),
        (check, survives(check)),
        (
            "Look at the current entry.",
            "grubby --info=DEFAULT.",
            "--remove-args.",
            "grubby --update-kernel=ALL --remove-args=NAME",
        ),
    )


def _unit_checks(unit, program, extra=()):
    exe = c.query(
        "exec",
        unit,
        f"{unit} runs {program}",
        program,
        lambda v: any(x.startswith("ExecStart=") and program in x for x in v),
        area="Unit file",
        skills=("services.units",),
        concept="unit files",
        explanation="ExecStart names the program; daemon-reload makes systemd read the file again.",
    )
    return (exe, _active(unit, skills=("services.control", "services.status")), _boot(unit), *extra)


def _write_unit(rng):
    unit = "lab-beacon.service"
    checks = _unit_checks(unit, "/usr/bin/sleep")
    text = "[Unit]\\nDescription=Beacon\\n[Service]\\nExecStart=/usr/bin/sleep infinity\\n[Install]\\nWantedBy=multi-user.target\\n"  # noqa: E501
    return _task(
        "Write a service unit",
        "A beacon process must be managed by systemd.",
        (f"Create {unit} that runs '/usr/bin/sleep infinity'.", "It runs now and starts at boot."),
        ("services.units", "services.enable", "services.control"),
        {},
        (
            f"printf '{text}' | sudo tee /etc/systemd/system/{unit}",
            "sudo systemctl daemon-reload",
            f"sudo systemctl enable --now {unit}",
        ),
        (*checks, survives(checks[1])),
        (
            "A unit has three sections.",
            "man systemd.service.",
            "Enabling needs an [Install] section.",
            "ExecStart=, WantedBy=multi-user.target",
        ),
        wrong=(
            (
                "no install section",
                (
                    f"printf '[Service]\\nExecStart=/usr/bin/sleep infinity\\n' | sudo tee /etc/systemd/system/{unit}",
                    "sudo systemctl daemon-reload",
                    f"sudo systemctl start {unit}",
                ),
                ("enabled:",),
            ),
        ),
    )


def _broken_service(rng):
    unit = "lab-collector.service"
    checks = _unit_checks(unit, "/usr/bin/sleep")
    return _task(
        "A service will not start",
        f"{unit} should collect data in the background but fails.",
        (f"{unit} runs '/usr/bin/sleep infinity', is running and starts at boot.",),
        ("services.units", "services.status", "services.control", "services.enable", "logs.journal"),
        S(("service", unit, "broken")),
        (
            f"sudo sed -i 's#^ExecStart=.*#ExecStart=/usr/bin/sleep infinity#' /etc/systemd/system/{unit}",
            "sudo systemctl daemon-reload",
            f"sudo systemctl enable --now {unit}",
        ),
        (*checks, survives(checks[1])),
        (
            "Ask systemd why.",
            "systemctl status and journalctl -u.",
            "The program named does not exist.",
            "Fix ExecStart, daemon-reload, enable --now.",
        ),
        wrong=(("started without fixing", (f"sudo systemctl enable --now {unit} || true",), ("exec:",)),),
    )


def _unit_override(rng):
    unit = "lab-web.service"
    always = c.query(
        "exec",
        unit,
        f"{unit} is restarted when it stops",
        "Restart=always",
        lambda v: "Restart=always" in v,
        area="Drop-in",
        skills=("services.units",),
        concept="drop-in files",
        explanation="A drop-in adds settings without editing the unit file.",
    )
    original = c.query(
        "exec",
        unit,
        "The original description is unchanged",
        f"Lab service {unit}",
        lambda v: f"Description=Lab service {unit}" in v,
        key="original",
        area="Preservation",
        skills=("services.units",),
        concept="drop-in files",
        explanation="Do not rewrite the unit to change one setting.",
        weight=0,
    )
    return _task(
        "Change a unit without editing it",
        f"{unit} is not restarted after a crash.",
        (f"systemd restarts {unit} whenever it stops (Restart=always), using a drop-in.", "It is running."),
        ("services.units", "services.control"),
        S(("service", unit, "good")),
        (
            f"sudo mkdir -p /etc/systemd/system/{unit}.d",
            f"printf '[Service]\\nRestart=always\\n' | sudo tee /etc/systemd/system/{unit}.d/restart.conf",
            "sudo systemctl daemon-reload",
            f"sudo systemctl restart {unit}",
        ),
        (always, original, _active(unit)),
        (
            "systemctl edit creates a drop-in.",
            "man systemd.unit: drop-in.",
            "daemon-reload afterwards.",
            "[Service] Restart=always",
        ),
    )


def _mask_service(rng):
    unit = "lab-legacy.service"
    checks = (_boot(unit, "masked", skills=("services.enable", "services.control")), _active(unit, False))
    return _task(
        "Make sure a service can never start",
        f"{unit} must not be started by anyone, not even by hand.",
        (f"Stop {unit} and mask it.",),
        ("services.control", "services.enable"),
        S(("service", unit, "good"), ("start", unit)),
        (
            f"sudo systemctl stop {unit}",
            f"sudo mv /etc/systemd/system/{unit} /etc/systemd/system/{unit}.keep",
            "sudo systemctl daemon-reload",
            f"sudo systemctl mask {unit}",
        ),
        checks,
        (
            "Disabled units can still be started.",
            "man systemctl: mask.",
            "A unit file in /etc must be moved aside first.",
            "systemctl mask UNIT",
        ),
    )


def _dependency(unit, other, title, scenario, setup, relation):
    dep = c.query(
        "deps",
        unit,
        f"{unit} wants {other}" + (" and starts after it" if relation == "order" else ""),
        other,
        lambda v: (
            any(x.startswith("Wants=") and other in x.split("=", 1)[1].split() for x in v)
            and (relation != "order" or any(x.startswith("After=") and other in x.split("=", 1)[1].split() for x in v))
        ),
        area="Dependencies",
        skills=("services.deps",),
        concept="unit dependencies",
        explanation="Wants= pulls a unit in; After= orders it. Neither implies the other.",
    )
    body = f"[Unit]\\nWants={other}\\n" + (f"After={other}\\n" if relation == "order" else "")
    return _task(
        title,
        scenario,
        (
            f"Starting {unit} also starts {other}" + (", and waits for it first." if relation == "order" else "."),
            f"{unit} is running.",
        ),
        ("services.deps", "services.units"),
        setup,
        (
            f"sudo mkdir -p /etc/systemd/system/{unit}.d",
            f"printf '{body}' | sudo tee /etc/systemd/system/{unit}.d/deps.conf",
            "sudo systemctl daemon-reload",
            f"sudo systemctl restart {unit}",
        ),
        (dep, _active(unit), _active(other)),
        (
            "Dependencies are unit settings.",
            "man systemd.unit: Wants, After.",
            "Use a drop-in.",
            "[Unit] Wants=... After=...",
        ),
    )


def _add_wants(rng):
    return _dependency(
        "lab-app.service",
        "lab-cache.service",
        "Start a helper with an application",
        "lab-app needs lab-cache whenever it runs.",
        S(("service", "lab-app.service", "good"), ("service", "lab-cache.service", "good")),
        "wants",
    )


def _service_order(rng):
    return _dependency(
        "lab-front.service",
        "lab-store.service",
        "Start things in the right order",
        "lab-front fails when lab-store is not up first.",
        S(("service", "lab-front.service", "good"), ("service", "lab-store.service", "good")),
        "order",
    )


def _boot_ready(rng):
    one, two = "lab-sensor.service", "firewalld.service"
    checks = (
        _boot(one),
        _boot(two, skills=("services.enable", "services.network")),
        _active(one),
        _active(two, skills=("services.control", "services.network")),
    )
    return _task(
        "Ready after a reboot",
        "After the last reboot neither the firewall nor the sensor service came back.",
        (f"{one} and firewalld are running and start at boot.",),
        ("services.enable", "services.control", "services.network"),
        S(("service", one, "good"), ("disable", two), ("stop", two)),
        (f"sudo systemctl enable --now {one} {two}",),
        (*checks, survives(checks[2]), survives(checks[3])),
        ("Check both.", "systemctl is-enabled", "enable --now takes several units.", "systemctl enable --now A B"),
        wrong=(("started only", (f"sudo systemctl start {one} {two}",), ("enabled:",)),),
    )


def _time_service(rng):
    unit = "chronyd.service"
    checks = (
        _active(unit, skills=("services.control", "services.network", "services.status")),
        _boot(unit, skills=("services.enable", "services.network")),
    )
    return _task(
        "Bring network time back",
        "Clocks drift: the time service was switched off.",
        ("chronyd is running and starts at boot.",),
        ("services.control", "services.enable", "services.network", "services.status"),
        S(("disable", unit), ("stop", unit)),
        (f"sudo systemctl enable --now {unit}",),
        (*checks, survives(checks[0])),
        (
            "Check both the state and the boot setting.",
            "systemctl status chronyd",
            "enable --now does both.",
            "systemctl enable --now UNIT",
        ),
        wrong=(("started only", (f"sudo systemctl start {unit}",), ("enabled:",)),),
    )


def _timer_requires(rng):
    return _dependency(
        "lab-report.service",
        "lab-db.service",
        "A report needs its database",
        "lab-report produces nothing when lab-db has not been started first.",
        S(("service", "lab-report.service", "good"), ("service", "lab-db.service", "good")),
        "order",
    )


def _syslog_errors(rng):
    facility = rng.choice(("local1", "local2", "local4"))
    path = f"/var/log/lab-{facility}-errors.log"
    check = _syslog(facility, path)
    return _task(
        "Record one facility separately",
        f"Messages of the facility {facility} must be kept for review.",
        (
            f"{facility} messages of priority info and above are written to {path}.",
            "Use a file of your own in /etc/rsyslog.d.",
        ),
        ("logs.rsyslog",),
        {},
        (f"echo '{facility}.info {path}' | sudo tee /etc/rsyslog.d/review.conf", "sudo systemctl restart rsyslog"),
        (check, survives(check)),
        (
            "A selector is facility.priority.",
            "man rsyslog.conf.",
            "Restart the service afterwards.",
            "FACILITY.info FILE",
        ),
    )


def _kernel_arg_change(rng):
    mode = rng.choice((2, 3, 4))
    check = c.query(
        "kargs",
        "",
        f"The default boot entry has lab_mode={mode} and no other lab_mode",
        f"lab_mode={mode}",
        lambda v: [x for x in v if x.startswith("lab_mode=")] == [f"lab_mode={mode}"],
        area="Boot loader",
        skills=("boot.loader",),
        concept="kernel arguments",
        explanation="--args replaces the value of an argument that is already there.",
    )
    return _task(
        "Change a kernel argument",
        "The kernel argument lab_mode is set to 1, and the vendor asks for another value.",
        (f"The default boot entry uses lab_mode={mode}.",),
        ("boot.loader",),
        S(("karg", "lab_mode")),
        (f"sudo grubby --update-kernel=DEFAULT --args=lab_mode={mode}",),
        (check, survives(check)),
        ("Read the entry first.", "grubby --info=DEFAULT.", "--args sets a value.", "grubby --args=NAME=VALUE"),
    )


def _server_mode(rng):
    unit = "lab-api.service"
    target = c.query(
        "target",
        "",
        "The default target is multi-user.target",
        "multi-user.target",
        lambda v: v == "multi-user.target",
        area="Default target",
        skills=("boot.target_default",),
        concept="boot targets",
        explanation="The default target is a link that systemd follows at boot.",
    )
    service = _boot(unit)
    return _task(
        "Make it a proper server",
        "This host starts a desktop and forgets its API service at every restart.",
        ("It boots into multi-user.target.", f"{unit} is running and starts at boot."),
        ("boot.target_default", "services.enable", "services.control"),
        S(("target", "graphical"), ("service", unit, "good")),
        ("sudo systemctl set-default multi-user.target", f"sudo systemctl enable --now {unit}"),
        (target, service, _active(unit), survives(target), survives(service)),
        (
            "Two separate boot settings.",
            "get-default and is-enabled.",
            "set-default, then enable.",
            "set-default NAME.target ; enable --now UNIT",
        ),
    )


_BUILD = {
    "start-service": _start_service,
    "stop-service": _stop_service,
    "default-target": _default_target,
    "tuned-set": _tuned_set,
    "kill-process": _kill_process,
    "keep-journal": _keep_journal,
    "start-niced": _start_niced,
    "write-unit": _write_unit,
    "mask-service": _mask_service,
    "renice": _renice,
    "recommended-profile": _recommended_profile,
    "journal-extract": _journal_extract,
    "syslog-rule": _syslog_rule,
    "kernel-arg": _kernel_arg,
    "add-wants": _add_wants,
    "stop-politely": _stop_politely,
    "graphical-default": _graphical_default,
    "journal-limit": _journal_limit,
    "broken-service": _broken_service,
    "service-order": _service_order,
    "runaway": _runaway,
    "profile-drift": _profile_drift,
    "syslog-broken": _syslog_broken,
    "kernel-arg-remove": _kernel_arg_remove,
    "journal-volatile": _journal_volatile,
    "log-search": _log_search,
    "unit-override": _unit_override,
    "boot-ready": _boot_ready,
    "time-service": _time_service,
    "timer-requires": _timer_requires,
    "syslog-errors": _syslog_errors,
    "kernel-arg-change": _kernel_arg_change,
    "server-mode": _server_mode,
}
