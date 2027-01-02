"""SELinux modes, labels, booleans and ports; firewalld zones, rules and restrictions."""

import random

from .. import checks as c
from .accounts import survives
from .base import Exercise, Prompt, complete_solution, early

KEY = "security"
TITLE = "SELinux and firewall"
SCENARIOS = {
    1: ("enforce", "permissive", "label-dir", "restore-file", "allow-port", "boolean-on", "open-service",
        "open-port", "default-zone"),
    2: ("boot-mode", "share-label", "restore-tree", "ssh-port", "boolean-off", "close-service", "source-zone",
        "reject-host"),
    3: ("web-403", "moved-file", "port-label", "boolean-runtime", "runtime-only", "too-open", "web-and-firewall",
        "relabel-custom"),
}  # fmt: skip

CONCEPT = """SELinux labels files, ports and processes, and allows only what policy says, whatever the file permissions.
A label set with chcon is lost at relabelling; `semanage fcontext` records the rule and `restorecon` applies it.
firewalld keeps a runtime and a permanent configuration per zone: change both, or add --permanent and reload."""

EXAMPLE = """Task: label /srv/docs for the web server so that it survives relabelling.

1. ls -Zd /srv/docs
2. sudo semanage fcontext -a -t httpd_sys_content_t "/srv/docs(/.*)?"
3. sudo restorecon -Rv /srv/docs"""

PROMPTS = (
    Prompt(
        "chcon",
        "Why is chcon not enough for a permanent label?",
        "A relabel or restorecon resets it to what the policy's file context rules say.",
        ("I mentioned relabelling or restorecon",),
    ),
    Prompt(
        "permanent",
        "What happens to a runtime-only firewall rule after a reload or reboot?",
        "It disappears: only the permanent configuration is loaded.",
        ("I said it is lost",),
    ),
    Prompt(
        "evidence",
        "Where would you look to confirm that SELinux denied something?",
        "The audit log, for AVC messages, with ausearch or the journal.",
        ("I named the audit log or ausearch",),
    ),
)

PREDICTIONS = {
    1: "Before you type: which command shows the current state, and which the permanent one?",
    2: "Before you type: what should still be true after a reboot?",
    3: "Before you type: gather evidence. Which layer is refusing, and how do you know?",
}

SITES = ("billing", "intranet", "warehouse", "reporting", "staging", "archive", "monitoring", "print")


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
        manuals=("semanage-fcontext(8)", "restorecon(8)", "setsebool(8)", "semanage-port(8)", "firewall-cmd(1)",
                 "selinux(8)"),  # fmt: skip
        requires=("semanage", "restorecon", "firewall-cmd", "getsebool"),
        packages=("policycoreutils-python-utils", "firewalld"),
        diagram={},
        **parts,
    )


def _task(title, scenario, requirements, skills, steps, reference, checks, hints, **extra):
    return {
        "title": title,
        "scenario": scenario,
        "requirements": tuple(requirements),
        "constraints": tuple(extra.pop("constraints", ("Keep SELinux enforcing and the firewall running.",))),
        "learning": (title,),
        "skills": tuple(skills),
        "setup": {"steps": [list(s) for s in steps]},
        "reference": list(reference),
        "checks": tuple(checks),
        "hints": tuple(hints),
        "verify": extra.pop("verify", (("SELinux answers", "getenforce >/dev/null"),)),
        **extra,
    }


# --- checks ------------------------------------------------------------------


def _mode(now, boot, skills=("selinux.modes",)):
    return c.query("selinux", "", f"SELinux is {now} now and {boot} after boot", f"now {now}, boot {boot}",
                   lambda v: v == [f"now {now}", f"boot {boot}"], key="mode", area="Modes", skills=skills,
                   concept="SELinux modes", explanation="setenforce changes now; /etc/selinux/config changes boot.")  # fmt: skip  # noqa: E501


def _context(path, kind, skills, key=""):
    return c.query("context", path, f"{path} has the type {kind}", kind, lambda v: v == kind,
                   key=key or f"context:{path}", area="Labels", skills=skills, concept="SELinux contexts",
                   explanation="ls -Z shows the label; restorecon applies the policy's rules.")  # fmt: skip


def _rule(path, kind, skills=("selinux.contexts",)):
    return c.query("fcontext", "", f"A permanent rule gives {path} and what is below it the type {kind}", kind,
                   lambda v: f"{path}(/.*)? {kind}" in v, key="fcontext", area="File context rules", skills=skills,
                   concept="file context rules", explanation="semanage fcontext -a records the rule.")  # fmt: skip


def _boolean(name, value, skills=("selinux.booleans",)):
    return c.query("boolean", name, f"The boolean {name} is {value}, now and after a reboot", value,
                   lambda v: v == [f"now {value}", f"boot {value}"], key=f"bool:{name}", area="Booleans",
                   skills=skills, concept="SELinux booleans",
                   explanation="setsebool -P changes it now and keeps it.")  # fmt: skip


def _port(kind, port, skills=("selinux.ports",), present=True):
    return c.query("ports", kind, f"{port}/tcp {'is' if present else 'is not'} labelled {kind}", f"{port}/tcp",
                   lambda v: (f"{port}/tcp" in v) == present, key=f"port:{port}", area="Port labels",
                   skills=skills, concept="SELinux ports",
                   explanation="semanage port -a adds a port to a type; -m moves one that has a type.")  # fmt: skip


def _zone(zone, item, present=True, where=("runtime", "permanent"), skills=("firewall.rules",), key=""):
    kind, value = item
    checks = []
    for layer in where:
        line = f"{layer} {kind} {value}"
        checks.append(
            c.query("zone", zone, f"Zone {zone}: {kind} {value} {'allowed' if present else 'removed'} ({layer})", line,
                    lambda v, line=line: (line in v) == present, key=key + f"fw:{zone}:{layer}:{value}",
                    area="Firewall rules", skills=skills, concept="firewalld zones",
                    explanation="Runtime applies now; --permanent survives a reload.")  # fmt: skip
        )
    return tuple(checks)


def _default_zone(zone, skills=("firewall.zones",)):
    return c.query("default-zone", "", f"The default zone is {zone}", zone, lambda v: v == zone, key="default-zone",
                   area="Zones", skills=skills, concept="firewalld zones",
                   explanation="firewall-cmd --set-default-zone changes both layers.")  # fmt: skip


def _fw(zone, flag):
    return (f"sudo firewall-cmd --zone={zone} {flag}", f"sudo firewall-cmd --zone={zone} {flag} --permanent")


def _label_commands(path, kind):
    return (f'sudo semanage fcontext -a -t {kind} "{path}(/.*)?"', f"sudo restorecon -R {path}")


def _dir(rng):
    return f"/srv/{rng.choice(('site', 'web', 'pages', 'portal', 'docs', 'shop'))}{rng.randrange(1, 9)}"


# --- SELinux -----------------------------------------------------------------


def _enforce(rng):
    return _task("Enforce SELinux", "SELinux was left permissive after a test.",
                 ("SELinux is enforcing now and after a reboot.",), ("selinux.modes",),
                 [("selinux-mode", "permissive", "permissive")],
                 ("sudo setenforce 1", "sudo sed -i 's/^SELINUX=.*/SELINUX=enforcing/' /etc/selinux/config"),
                 (_mode("enforcing", "enforcing"),),
                 ("Two places decide the mode.", "getenforce and /etc/selinux/config.", "setenforce acts now.",
                  "setenforce 1 ; SELINUX=enforcing"),
                 constraints=())  # fmt: skip


def _permissive(rng):
    return _task("Troubleshoot in permissive mode",
                 "For one maintenance window, denials must be logged but not enforced, without changing boot.",
                 ("SELinux is permissive now.", "It is still enforcing after a reboot."), ("selinux.modes",), [],
                 ("sudo setenforce 0",), (_mode("permissive", "enforcing"),),
                 ("Only the running mode changes.", "man setenforce.", "Leave the config file alone.", "setenforce 0"),
                 constraints=("Do not edit /etc/selinux/config.",),
                 wrong=(("changed boot too", ("sudo setenforce 0",
                          "sudo sed -i 's/^SELINUX=.*/SELINUX=permissive/' /etc/selinux/config"), ("mode",)),))  # fmt: skip  # noqa: E501


def _boot_mode(rng):
    check = _mode("enforcing", "enforcing")
    return _task("It will not survive a reboot", "getenforce says Enforcing, but auditors found another boot setting.",
                 ("SELinux stays enforcing after a reboot.",), ("selinux.modes",),
                 [("selinux-mode", "enforcing", "permissive")],
                 ("sudo sed -i 's/^SELINUX=.*/SELINUX=enforcing/' /etc/selinux/config",), (check, survives(check)),
                 ("Compare now and boot.", "sestatus shows both.", "The file is in /etc/selinux.",
                  "SELINUX=enforcing in /etc/selinux/config"),
                 constraints=(),
                 wrong=(("only checked", ("getenforce",), ()),))  # fmt: skip


def _label(title, scenario, path, kind, skills, steps=()):
    rule, label = _rule(path, kind), _context(path, kind, skills)
    return _task(title, scenario, (f"{path} and everything below it has the type {kind}, permanently.",), skills,
                 [("page", path, "hello"), *steps], _label_commands(path, kind),
                 (rule, label, _context(f"{path}/index.html", kind, skills), survives(label)),
                 ("A permanent label needs a rule.", "man semanage-fcontext.", "Then apply it with restorecon.",
                  'semanage fcontext -a -t TYPE "DIR(/.*)?"'),
                 wrong=(("chcon only", (f"sudo chcon -R -t {kind} {path}",), ("fcontext",)),))  # fmt: skip


def _label_dir(rng):
    path = _dir(rng)
    return _label("Label a web directory", f"The web server will serve {path}.", path, "httpd_sys_content_t",
                  ("selinux.contexts",))  # fmt: skip


def _share_label(rng):
    path = _dir(rng)
    return _label("Label a shared directory", f"{path} will be read by several services.", path, "public_content_t",
                  ("selinux.contexts",))  # fmt: skip


def _relabel_custom(rng):
    path = _dir(rng)
    return _label("A label that keeps being lost", f"{path} was labelled with chcon and a relabel undid it.", path,
                  "httpd_sys_content_t", ("selinux.contexts", "selinux.diagnose"))  # fmt: skip


def _restore(title, scenario, path, wrong_type, files, skills):
    checks = tuple(_context(p, "httpd_sys_content_t", skills, key=f"context:{n}") for n, p in enumerate(files))
    return _task(title, scenario, (f"The files under {path} have their default labels again.",), skills,
                 [("page", path, "hello"), ("mislabel", path, wrong_type)], (f"sudo restorecon -Rv {path}",),
                 (*checks, survives(checks[0])),
                 ("The policy knows the right label.", "ls -Z ; matchpathcon shows the default.",
                  "restorecon applies it.", "restorecon -R PATH"),
                 wrong=(("looked only", (f"ls -lZ {path}",), ()),))  # fmt: skip


def _restore_file(rng):
    path = f"/var/www/{rng.choice(('help', 'news', 'status', 'info', 'team'))}"
    return _restore("Restore a default label", f"The page in {path} was given the wrong type.", path, "user_home_t",
                    (f"{path}/index.html",), ("selinux.restore",))  # fmt: skip


def _restore_tree(rng):
    path = f"/var/www/{rng.choice(('intranet', 'portal', 'reports', 'manual', 'handbook'))}"
    return _restore("Restore a whole tree", f"Everything below {path} carries labels from somewhere else.", path,
                    "tmp_t", (path, f"{path}/index.html"), ("selinux.restore", "selinux.contexts"))  # fmt: skip


def _moved_file(rng):
    path = f"/var/www/{rng.choice(('release', 'download', 'media', 'assets', 'public'))}"
    return _restore("Moved files are refused",
                    f"Content moved from a home directory to {path} is rejected by the web server.", path,
                    "user_home_t", (path, f"{path}/index.html"), ("selinux.restore", "selinux.diagnose"))  # fmt: skip


def _web_403(rng):
    path = _dir(rng)
    label = _context(f"{path}/index.html", "httpd_sys_content_t", ("selinux.contexts", "selinux.diagnose"))
    rule = _rule(path, "httpd_sys_content_t")
    return _task("Permissions are right, access is still refused",
                 f"The web server gets 'permission denied' for {path}, although the file mode allows reading.",
                 (f"Give {path} the label the web server may read, permanently.",),
                 ("selinux.contexts", "selinux.diagnose", "selinux.restore"), [("page", path, "hello")],
                 _label_commands(path, "httpd_sys_content_t"),
                 (rule, label, c.query("selinux", "", "SELinux is still enforcing", "now enforcing",
                                       lambda v: "now enforcing" in v, key="enforcing", area="Security", weight=0,
                                       skills=("selinux.diagnose",), concept="SELinux modes",
                                       explanation="Switching SELinux off is not a repair."), survives(label)),
                 ("Mode bits are not the only control.", "ls -Z shows the type.", "Custom directories need a rule.",
                  "semanage fcontext, then restorecon"),
                 wrong=(("switched off", ("sudo setenforce 0",), ("context:",)),))  # fmt: skip


def _port_task(title, scenario, kind, port, skills, command=None):
    check = _port(kind, port, skills)
    return _task(title, scenario, (f"SELinux allows {kind.split('_')[0]} to use TCP port {port}.",), skills, [],
                 (command or f"sudo semanage port -a -t {kind} -p tcp {port}",), (check, survives(check)),
                 ("Ports have labels too.", "semanage port -l lists them.", "-a adds; -m changes.",
                  "semanage port -a -t TYPE -p tcp PORT"),
                 wrong=(("firewall instead", (f"sudo firewall-cmd --add-port={port}/tcp --permanent",), ()),))  # fmt: skip  # noqa: E501


def _allow_port(rng):
    port = rng.choice((82, 8282, 8383, 8585, 8686, 8787))
    return _port_task("Let the web server use another port", f"The web server must listen on {port}.", "http_port_t",
                      port, ("selinux.ports",))  # fmt: skip


def _ssh_port(rng):
    port = rng.choice((2222, 2022, 2200, 2244, 2299, 2322))
    return _port_task("Move SSH to another port", f"sshd will be moved to port {port}.", "ssh_port_t", port,
                      ("selinux.ports",))  # fmt: skip


def _port_label(rng):
    port = rng.choice((8101, 8102, 8103, 8104, 8105))
    return _port_task("The service cannot bind its port",
                      f"A web service configured for port {port} fails to start with 'permission denied'.",
                      "http_port_t", port, ("selinux.ports", "selinux.diagnose"))  # fmt: skip


BOOLEANS = ("httpd_can_network_connect", "httpd_enable_homedirs", "httpd_can_sendmail", "use_nfs_home_dirs",
            "httpd_use_nfs")  # fmt: skip


def _boolean_task(title, scenario, name, value, skills, steps=()):
    check = _boolean(name, value, skills)
    return _task(title, scenario, (f"Set the boolean {name} to {value}, and keep it after reboot.",), skills,
                 list(steps), (f"sudo setsebool -P {name} {value}",), (check, survives(check)),
                 ("Booleans are policy switches.", "getsebool -a lists them.", "-P makes it persistent.",
                  "setsebool -P NAME on|off"),
                 wrong=(("runtime only", (f"sudo setsebool {name} {value}",), ("bool:",)),))  # fmt: skip


def _boolean_on(rng):
    name = rng.choice(BOOLEANS)
    return _boolean_task("Switch a policy option on", "A service needs an optional behaviour.", name, "on",
                         ("selinux.booleans",))  # fmt: skip


def _boolean_off(rng):
    name = rng.choice(BOOLEANS)
    return _boolean_task("Withdraw a permission", "An option that was enabled is no longer wanted.", name, "off",
                         ("selinux.booleans",), [("boolean", name, "on")])  # fmt: skip


def _boolean_runtime(rng):
    name = rng.choice(BOOLEANS)
    return _boolean_task("It works until the reboot", f"{name} was switched on, but the change is gone after a reboot.",
                         name, "on", ("selinux.booleans", "selinux.diagnose"), [("boolean-now", name, "on")])  # fmt: skip  # noqa: E501


# --- firewall ----------------------------------------------------------------


def _open(title, scenario, zone, item, flag, skills, steps=(), **extra):
    rules = _zone(zone, item, skills=skills)
    return _task(title, scenario, (f"Zone {zone} allows {item[0]} {item[1]}, now and after a reload.",), skills,
                 list(steps), _fw(zone, flag), (*rules, survives(rules[1])),
                 ("firewalld has two layers.", "man firewall-cmd.", "Add it without and with --permanent.",
                  f"firewall-cmd {flag} [--permanent]"),
                 wrong=(("runtime only", (f"sudo firewall-cmd --zone={zone} {flag}",), ("fw:",)),),
                 alternatives=(("permanent then reload", (f"sudo firewall-cmd --permanent --zone={zone} {flag}",
                                "sudo firewall-cmd --reload")),), **extra)  # fmt: skip


def _open_service(rng):
    service = rng.choice(("http", "https", "nfs", "smtp", "dns", "ftp"))
    return _open("Allow a service", f"Clients must reach {service} on this server.", "public", ("service", service),
                 f"--add-service={service}", ("firewall.rules",))  # fmt: skip


def _open_port(rng):
    port = f"{rng.randrange(3000, 9999)}/tcp"
    return _open("Allow a port", f"An application listens on {port}.", "public", ("port", port), f"--add-port={port}",
                 ("firewall.rules",))  # fmt: skip


def _runtime_only(rng):
    port = f"{rng.randrange(3000, 9999)}/tcp"
    rules = _zone("public", ("port", port), where=("runtime", "permanent"))
    return _task("The rule vanished last night", f"Port {port} was opened but is closed again after every reload.",
                 (f"Port {port} stays open in zone public.",), ("firewall.rules", "firewall.zones"),
                 [("firewall", "runtime", "port", port, "public")],
                 (f"sudo firewall-cmd --permanent --zone=public --add-port={port}",),
                 (c.guard(rules[0]), rules[1], survives(rules[1])),
                 ("Compare the two layers.", "--list-all with and without --permanent.",
                  "Only the permanent one is missing.", "--permanent --add-port=P"),
                 wrong=(("only listed", ("sudo firewall-cmd --list-all",), ()),))  # fmt: skip


def _close_service(rng):
    service = rng.choice(("http", "https", "nfs", "smtp", "dns", "ftp"))
    rules = _zone("public", ("service", service), present=False)
    keep = _zone("public", ("service", "ssh"), where=("runtime",), key="keep:")[0]
    return _task("Withdraw access", f"{service} is no longer offered here.",
                 (f"Zone public no longer allows {service}, now or after reload.", "SSH stays allowed."),
                 ("firewall.rules", "firewall.restrict"), [("firewall", "both", "service", service, "public")],
                 _fw("public", f"--remove-service={service}"), (*rules, _guard(keep), survives(rules[1])),
                 ("Removal also has two layers.", "man firewall-cmd: --remove-service.", "Leave ssh alone.",
                  "--remove-service=NAME [--permanent]"),
                 wrong=(("runtime only", (f"sudo firewall-cmd --remove-service={service}",), ("fw:",)),))  # fmt: skip


def _guard(check):
    from dataclasses import replace

    return replace(check, weight=0)


def _default(rng):
    zone = rng.choice(("internal", "dmz", "work", "home", "drop"))
    check = _default_zone(zone)
    return _task("Change the default zone", f"Interfaces without an explicit zone should use {zone}.",
                 (f"The default zone is {zone}.",), ("firewall.zones",), [],
                 (f"sudo firewall-cmd --set-default-zone={zone}",), (check, survives(check)),
                 ("A zone is a set of rules.", "--get-default-zone shows it.", "--set-default-zone sets it.",
                  "firewall-cmd --set-default-zone=ZONE"), constraints=())  # fmt: skip


def _source_zone(rng):
    net = f"192.168.{rng.randrange(1, 250)}.0/24"
    port = f"{rng.randrange(3000, 9999)}/tcp"
    source = _zone("internal", ("source", net), skills=("firewall.zones", "firewall.restrict"))
    allowed = _zone("internal", ("port", port), skills=("firewall.rules", "firewall.restrict"))
    public = _zone("public", ("port", port), present=False, where=("runtime",), key="no:")[0]
    return _task("Only one network may use it", f"The application on {port} is for the network {net} only.",
                 (f"Traffic from {net} is handled by zone internal.", f"Zone internal allows {port}.",
                  f"Zone public does not allow {port}."),
                 ("firewall.zones", "firewall.restrict", "firewall.rules"), [],
                 (*_fw("internal", f"--add-source={net}"), *_fw("internal", f"--add-port={port}")),
                 (*source, *allowed, _guard(public), survives(source[1])),
                 ("Zones can be chosen by source address.", "--add-source.", "Open the port only there.",
                  "--zone=internal --add-source=NET ; --add-port=P"),
                 wrong=(("opened for everyone", _fw("public", f"--add-port={port}"), ("fw:",)),))  # fmt: skip


def _reject_host(rng):
    net = f"10.{rng.randrange(1, 250)}.{rng.randrange(1, 250)}.0/24"
    source = _zone("drop", ("source", net), skills=("firewall.restrict", "firewall.zones"))
    return _task("Shut out a network", f"Scans are coming from {net}.",
                 (f"All traffic from {net} is dropped, now and after a reboot.",),
                 ("firewall.restrict", "firewall.zones"), [], _fw("drop", f"--add-source={net}"),
                 (*source, survives(source[1])),
                 ("One zone discards everything.", "firewall-cmd --get-zones.", "Bind the source to it.",
                  "--zone=drop --add-source=NET"),
                 wrong=(("runtime only", (f"sudo firewall-cmd --zone=drop --add-source={net}",), ("fw:",)),))  # fmt: skip  # noqa: E501


def _too_open(rng):
    port = f"{rng.randrange(3000, 9999)}/tcp"
    service = rng.choice(("http", "ftp", "smtp", "dns"))
    one = _zone("public", ("port", port), present=False, skills=("firewall.restrict",))
    two = _zone("public", ("service", service), present=False, skills=("firewall.restrict",))
    keep = _zone("public", ("service", "ssh"), where=("runtime",), key="keep:")[0]
    return _task("More is open than should be", "An audit allows only SSH and the default services in zone public.",
                 (f"Remove {service} and port {port} from zone public, now and permanently.", "SSH stays allowed."),
                 ("firewall.restrict", "firewall.rules"),
                 [("firewall", "both", "port", port, "public"), ("firewall", "both", "service", service, "public")],
                 (*_fw("public", f"--remove-service={service}"), *_fw("public", f"--remove-port={port}")),
                 (*one, *two, _guard(keep), survives(one[1])),
                 ("List everything first.", "--list-all in both layers.", "Remove each one twice.",
                  "--remove-service / --remove-port"),
                 wrong=(("one of the two", _fw("public", f"--remove-service={service}"), ("fw:",)),))  # fmt: skip


def _web_and_firewall(rng):
    port = rng.choice((8282, 8383, 8585, 8686, 8787))
    rules = _zone("public", ("port", f"{port}/tcp"), skills=("firewall.rules",))
    label = _port("http_port_t", port, ("selinux.ports", "selinux.diagnose"))
    return _task("Two layers refuse", f"A web service must answer on port {port}, and nothing can reach it.",
                 (f"SELinux allows the web server to use {port}/tcp.", f"The firewall allows {port}/tcp permanently."),
                 ("selinux.ports", "selinux.diagnose", "firewall.rules"), [],
                 (f"sudo semanage port -a -t http_port_t -p tcp {port}", *_fw("public", f"--add-port={port}/tcp")),
                 (label, *rules, survives(label)),
                 ("SELinux and the firewall are separate.", "semanage port -l ; firewall-cmd --list-all.",
                  "Both need the port.", "semanage port -a ... ; firewall-cmd --add-port"),
                 wrong=(("firewall only", _fw("public", f"--add-port={port}/tcp"), ("port:",)),))  # fmt: skip


_BUILD = {
    "enforce": _enforce, "permissive": _permissive, "label-dir": _label_dir, "restore-file": _restore_file,
    "allow-port": _allow_port, "boolean-on": _boolean_on, "open-service": _open_service, "open-port": _open_port,
    "default-zone": _default, "boot-mode": _boot_mode, "share-label": _share_label, "restore-tree": _restore_tree,
    "ssh-port": _ssh_port, "boolean-off": _boolean_off, "close-service": _close_service, "source-zone": _source_zone,
    "reject-host": _reject_host, "web-403": _web_403, "moved-file": _moved_file, "port-label": _port_label,
    "boolean-runtime": _boolean_runtime, "runtime-only": _runtime_only, "too-open": _too_open,
    "web-and-firewall": _web_and_firewall, "relabel-custom": _relabel_custom,
}  # fmt: skip
