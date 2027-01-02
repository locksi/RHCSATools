"""Host names, name lookup and NetworkManager profiles.

The profiles are made on a dummy interface, so that a mistake can never cut the learner off. The checks prove
the configuration and what the kernel applied, not that another machine can be reached."""

import random

from .. import checks as c
from .accounts import survives
from .base import Exercise, Prompt, complete_solution, early

KEY = "network"
TITLE = "Networking"
SCENARIOS = {
    1: ("hostname", "hosts-entry", "static-ipv4", "static-ipv6", "read-address"),
    2: ("gateway-dns", "static-route", "autoconnect", "dual-stack", "second-address",
        "host-and-name", "read-route", "add-ipv6"),
    3: ("wrong-prefix", "wrong-address", "lost-after-reboot", "wrong-name", "full-profile", "read-dns"),
}
SITES = ("billing", "intranet", "warehouse", "reporting", "staging", "archive", "monitoring", "print")
DUMMY = "This lab uses a virtual interface of type dummy, so your console is never affected."

CONCEPT = """NetworkManager keeps connection profiles. `nmcli connection add` or `modify` changes a profile;
`nmcli connection up` applies it. The profile is what survives a reboot: an address set with `ip addr` does not.
Names are looked up in /etc/hosts first, then DNS, in the order nsswitch.conf gives."""

EXAMPLE = """Task: give interface dummy9 the address 10.9.9.9/24 permanently.

1. sudo nmcli connection add type dummy ifname dummy9 con-name demo ipv4.method manual ipv4.addresses 10.9.9.9/24
2. nmcli -g ipv4.addresses connection show demo
3. ip -brief address show dummy9"""

PROMPTS = (
    Prompt("profile", "Why is `ip addr add` not enough?", "It changes only the running kernel; no profile records it.",
           ("I mentioned reboot or the profile",)),  # fmt: skip
    Prompt("up", "Does `nmcli connection modify` change the running interface?",
           "No. The profile changes; `nmcli connection up` (or reapply) applies it.", ("I mentioned connection up",)),  # fmt: skip  # noqa: E501
    Prompt("order", "Where is a name looked up first?", "Normally /etc/hosts, then DNS (see nsswitch.conf).",
           ("I named /etc/hosts",)),  # fmt: skip
)

PREDICTIONS = {
    1: "Before you type: which command will show that it worked?",
    2: "Before you type: what is stored in the profile, and what is active now?",
    3: "Before you type: find what is wrong before you change it.",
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
        difficulty={1: "Foundation", 2: "Intermediate", 3: "Challenging"}[level], minutes={1: 8, 2: 12, 3: 18}[level],
        wrong=parts.pop("wrong", None) or early(reference), prediction=PREDICTIONS[level], concept=CONCEPT,
        prompts=PROMPTS, template="single", example=EXAMPLE,
        manuals=("nmcli(1)", "nmcli-examples(7)", "nm-settings(5)", "hostnamectl(1)", "hosts(5)"),
        requires=("nmcli", "hostnamectl", "ip"), packages=("NetworkManager", "iproute"), diagram={}, **parts,
    )  # fmt: skip


def _task(title, scenario, requirements, skills, steps, reference, checks, hints, **extra):
    return {
        "title": title,
        "scenario": scenario,
        "requirements": tuple(requirements),
        "constraints": tuple(extra.pop("constraints", ("Do not change the eth0 connection.",))),
        "learning": (title,),
        "skills": tuple(skills),
        "setup": {"steps": [list(s) for s in steps]},
        "reference": list(reference),
        "checks": tuple(checks),
        "hints": tuple(hints),
        "verify": extra.pop("verify", (("NetworkManager answers", "nmcli general status >/dev/null"),)),
        **extra,
    }


# --- checks ------------------------------------------------------------------


def _profile(name, setting, value, skills, what):
    """A stored setting of a connection profile."""

    def judge(lines):
        for line in lines:
            key, _, found = line.partition(" ")
            if key == setting:
                return value in [x.strip() for x in found.replace(";", ",").split(",")]
        return False

    return c.query("nmcli", name, f"Profile {name}: {what}", f"{setting} {value}", judge,
                   key=f"profile:{setting}:{value}", area="Saved profile", skills=skills,
                   concept="connection profiles", explanation="nmcli connection show NAME lists the profile.")  # fmt: skip  # noqa: E501


def _live(device, address, skills, key="live"):
    return c.query("addresses", "", f"{device} has the address {address} now", f"{device} {address}",
                   lambda v: f"{device} {address}" in v, key=f"{key}:{address}", area="Active configuration",
                   skills=skills, concept="interface addresses",
                   explanation="A profile takes effect when the connection is brought up.")  # fmt: skip


def _route(line, skills):
    return c.query("routes", "", f"The routing table has: {line}", line,
                   lambda v: any(x.startswith(line) for x in v), key=f"route:{line}", area="Active configuration",
                   skills=skills, concept="routes", explanation="ip route shows what the kernel uses.")  # fmt: skip


def _hostname(name, skills):
    return c.query("hostname", "", f"The static host name is {name}", name, lambda v: v == name, key="hostname",
                   area="Host name", skills=skills, concept="host names",
                   explanation="hostnamectl set-hostname writes /etc/hostname.")  # fmt: skip


def _hosts(address, name, skills, present=True):
    def judge(lines):
        found = [x.split()[0] for x in lines if name in x.split()[1:]]
        return (found[:1] == [address]) if present else address not in found

    return c.query("hosts", "", f"{name} resolves to {address} from /etc/hosts", f"{address} {name}", judge,
                   key="hosts", area="Name lookup", skills=skills, concept="name resolution",
                   explanation="The first matching line in /etc/hosts wins.")  # fmt: skip


def _net(rng):
    return f"10.{rng.randrange(20, 200)}.{rng.randrange(1, 250)}"


def _add(name, device, *settings):
    return " ".join((f"sudo nmcli connection add type dummy ifname {device} con-name {name}", *settings))


# --- scenarios ---------------------------------------------------------------


def _set_hostname(rng):
    name = f"{rng.choice(('web', 'db', 'mail', 'build', 'proxy'))}{rng.randrange(2, 99)}.lab.example"
    check = _hostname(name, ("net.hostname",))
    return _task("Name the server", "The server has a provisional name.", (f"Its static host name is {name}.",),
                 ("net.hostname",), [], (f"sudo hostnamectl set-hostname {name}",), (check, survives(check)),
                 ("One command writes it permanently.", "man hostnamectl.", "set-hostname.", "hostnamectl set-hostname"),  # noqa: E501
                 constraints=(), wrong=(("runtime only", (f"sudo hostname {name}",), ("hostname",)),))  # fmt: skip


def _hosts_entry(rng):
    name, address = f"{rng.choice(('files', 'time', 'repo', 'vault', 'ldap'))}.lab.example", f"{_net(rng)}.20"
    check = _hosts(address, name, ("net.resolution",))
    return _task("A name without DNS", f"{name} is not in DNS yet.", (f"{name} resolves to {address}.",),
                 ("net.resolution",), [], (f"echo '{address} {name}' | sudo tee -a /etc/hosts",),
                 (check, survives(check)),
                 ("A local file is consulted first.", "man 5 hosts.", "Address, then name.", "a line in /etc/hosts"),
                 constraints=(), wrong=(("wrong order", (f"echo '{name} {address}' | sudo tee -a /etc/hosts",), ()),))  # fmt: skip  # noqa: E501


def _static(title, scenario, name, address, family, skills):
    method = _profile(name, f"{family}.method", "manual", skills, f"{family} is configured manually")
    stored = _profile(name, f"{family}.addresses", address, skills, f"it holds {address}")
    live = _live("dummy0", address, skills)
    other = "ipv4.method disabled " if family == "ipv6" else ""
    return _task(title, scenario,
                 (f"Create a connection named {name} for interface dummy0 (type dummy).",
                  f"It has the static address {address}.", "It is active now and after a reboot."),
                 skills, [], (_add(name, "dummy0", f"{other}{family}.method manual {family}.addresses {address}"),),
                 (method, stored, live, survives(live)),
                 ("Add a profile, not just an address.", "man nmcli-examples.", "Method and address together.",
                  f"connection add ... {family}.method manual {family}.addresses"),
                 constraints=(DUMMY,),
                 wrong=(("address without profile", ("sudo ip link add dummy0 type dummy",
                          f"sudo ip addr add {address} dev dummy0", "sudo ip link set dummy0 up"), ("profile:",)),))  # fmt: skip  # noqa: E501


def _static4(rng):
    name = rng.choice(("backup", "storage", "mgmt", "heartbeat", "replica"))
    return _static("A static IPv4 address", "A second network needs a fixed address.", name, f"{_net(rng)}.5/24",
                   "ipv4", ("net.ipv4",))  # fmt: skip


def _static6(rng):
    name = rng.choice(("v6net", "cluster", "sensors", "uplink6", "lab6"))
    address = f"fd00:{rng.randrange(1, 4000):x}::{rng.randrange(2, 200):x}/64"
    return _static("A static IPv6 address", "The new network is IPv6 only.", name, address, "ipv6", ("net.ipv6",))


def _read_address(rng):
    address = f"{_net(rng)}.{rng.randrange(2, 250)}/26"
    answer = "/home/student/address.txt"
    check = c.text_contains(answer, address, "the address with its prefix", key="answer", area="Inspection",
                            skills=("net.inspect",))  # fmt: skip
    return _task("Find an address", "An interface other than eth0 has been configured and nobody wrote it down.",
                 (f"Write the IPv4 address of interface dummy0, with prefix length, into {answer}.",),
                 ("net.inspect",), [("nmcon", "undocumented", "dummy0", address, "yes")],
                 (f"ip -4 -brief address show dummy0 | awk '{{print $3}}' > {answer}",), (check,),
                 ("Ask the kernel.", "man ip-address.", "-brief is compact.", "ip -br a"), constraints=(),
                 wrong=(("no prefix", (f"echo {address.split('/')[0]} > {answer}",), ("answer",)),))  # fmt: skip


def _gateway_dns(rng):
    net, name = _net(rng), rng.choice(("office", "dmz", "branch", "factory", "campus"))
    skills = ("net.ipv4", "net.routes", "net.resolution")
    checks = (_profile(name, "ipv4.addresses", f"{net}.10/24", ("net.ipv4",), "the address"),
              _profile(name, "ipv4.gateway", f"{net}.1", ("net.routes",), "the gateway"),
              _profile(name, "ipv4.dns", f"{net}.53", ("net.resolution",), "the DNS server"),
              _live("dummy0", f"{net}.10/24", ("net.ipv4",)))  # fmt: skip
    return _task("Address, gateway and DNS", "A branch network needs a complete profile.",
                 (f"Connection {name} on dummy0: address {net}.10/24, gateway {net}.1, DNS {net}.53.",), skills, [],
                 (_add(name, "dummy0", f"ipv4.method manual ipv4.addresses {net}.10/24 ipv4.gateway {net}.1",
                       f"ipv4.dns {net}.53"),),
                 (*checks, survives(checks[-1])),
                 ("Three settings beside the method.", "man nm-settings, ipv4.", "gateway and dns.",
                  "ipv4.gateway ipv4.dns"), constraints=(DUMMY,),
                 wrong=(("no DNS", (_add(name, "dummy0", f"ipv4.method manual ipv4.addresses {net}.10/24",
                                         f"ipv4.gateway {net}.1"),), ("profile:ipv4.dns",)),))  # fmt: skip


def _static_route(rng):
    net, name = _net(rng), rng.choice(("transit", "core", "edge", "link", "peer"))
    far = f"172.{rng.randrange(16, 31)}.{rng.randrange(1, 250)}.0/24"
    skills = ("net.routes",)
    stored = _profile(name, "ipv4.routes", f"{far} {net}.254", skills, f"route to {far}")
    live = _route(f"{far} via {net}.254", skills)
    return _task("Add a static route", f"The network {far} is behind the router {net}.254.",
                 (f"Connection {name} routes {far} through {net}.254, now and after a reboot.",), skills,
                 [("nmcon", name, "dummy0", f"{net}.10/24", "yes")],
                 (f"sudo nmcli connection modify {name} +ipv4.routes '{far} {net}.254'",
                  f"sudo nmcli connection up {name}"),
                 (stored, live, survives(live)),
                 ("Routes belong to the profile.", "man nmcli: +ipv4.routes.", "Then bring it up again.",
                  "+ipv4.routes 'NET GATEWAY'"), constraints=(DUMMY,),
                 wrong=(("runtime only", (f"sudo ip route add {far} via {net}.254",), ("profile:",)),))  # fmt: skip


def _autoconnect(rng):
    net, name = _net(rng), rng.choice(("nightly", "audit", "mirror", "sync", "vault"))
    stored = _profile(name, "connection.autoconnect", "yes", ("net.troubleshoot",), "starts automatically")
    live = _live("dummy0", f"{net}.7/24", ("net.troubleshoot",))
    return _task("Down after every reboot", f"The connection {name} works until the server restarts.",
                 (f"{name} comes up by itself at boot and is up now.",), ("net.troubleshoot", "net.inspect"),
                 [("nmcon", name, "dummy0", f"{net}.7/24", "no")],
                 (f"sudo nmcli connection modify {name} connection.autoconnect yes",), (stored, c.guard(live), survives(live)),  # noqa: E501
                 ("Compare the profile with what you expect.", "nmcli connection show NAME.", "One setting is no.",
                  "connection.autoconnect yes"), constraints=(DUMMY,),
                 wrong=(("only brought up", (f"sudo nmcli connection up {name}",), ("profile:",)),))  # fmt: skip


def _dual(rng):
    net, name = _net(rng), rng.choice(("dual", "front", "service", "public", "access"))
    six = f"fd00:{rng.randrange(1, 4000):x}::10/64"
    checks = (_profile(name, "ipv4.addresses", f"{net}.10/24", ("net.ipv4",), "the IPv4 address"),
              _profile(name, "ipv6.addresses", six, ("net.ipv6",), "the IPv6 address"),
              _live("dummy0", f"{net}.10/24", ("net.ipv4",)), _live("dummy0", six, ("net.ipv6",)))  # fmt: skip
    return _task("IPv4 and IPv6 together", "A service must be reachable with both protocols.",
                 (f"Connection {name} on dummy0 with {net}.10/24 and {six}.",), ("net.ipv4", "net.ipv6", "net.inspect"), [],  # noqa: E501
                 (_add(name, "dummy0", f"ipv4.method manual ipv4.addresses {net}.10/24",
                       f"ipv6.method manual ipv6.addresses {six}"),),
                 (*checks, survives(checks[-1])),
                 ("Both families live in one profile.", "man nm-settings.", "Set both methods.",
                  "ipv4.addresses and ipv6.addresses"), constraints=(DUMMY,),
                 wrong=(("IPv4 only", (_add(name, "dummy0", f"ipv4.method manual ipv4.addresses {net}.10/24"),),
                         ("live:fd00",)),))  # fmt: skip


def _second_address(rng):
    net, name = _net(rng), rng.choice(("virt", "alias", "shared", "cluster", "pool"))
    one = _live("dummy0", f"{net}.10/24", ("net.ipv4",))
    two = _live("dummy0", f"{net}.11/24", ("net.ipv4",))
    stored = _profile(name, "ipv4.addresses", f"{net}.11/24", ("net.ipv4",), "the added address")
    return _task("A second address", f"The connection {name} needs an additional address.",
                 (f"Add {net}.11/24 without removing {net}.10/24, permanently and now.",),
                 ("net.ipv4", "net.inspect"), [("nmcon", name, "dummy0", f"{net}.10/24", "yes")],
                 (f"sudo nmcli connection modify {name} +ipv4.addresses {net}.11/24",
                  f"sudo nmcli connection up {name}"),
                 (stored, c.guard(one), two, survives(two)),
                 ("A plus sign appends.", "man nmcli.", "Bring the connection up again.", "+ipv4.addresses"),
                 constraints=(DUMMY,),
                 wrong=(("replaced the first", (f"sudo nmcli connection modify {name} ipv4.addresses {net}.11/24",
                          f"sudo nmcli connection up {name}"), ("live:",)),))  # fmt: skip


def _repair(title, scenario, name, bad, good, rng_skills, hints):
    stored = _profile(name, "ipv4.addresses", good, rng_skills, f"the address is {good}")
    live = _live("dummy0", good, rng_skills)
    return _task(title, scenario, (f"Connection {name} must use {good}, now and after a reboot.",), rng_skills,
                 [("nmcon", name, "dummy0", bad, "yes")],
                 (f"sudo nmcli connection modify {name} ipv4.addresses {good}", f"sudo nmcli connection up {name}"),
                 (stored, live, survives(live)), hints, constraints=(DUMMY,))  # fmt: skip


def _wrong_prefix(rng):
    net, name = _net(rng), rng.choice(("lan", "segment", "floor", "rack", "zone"))
    return _repair("Some hosts cannot be reached", f"Connection {name} has the right address and the wrong prefix: "
                   "the network is a /24.", name, f"{net}.10/30", f"{net}.10/24", ("net.troubleshoot", "net.ipv4"),
                   ("Read the profile.", "The prefix decides what is local.", "modify, then up.", "ipv4.addresses A/24"))  # fmt: skip  # noqa: E501


def _wrong_address(rng):
    net, name = _net(rng), rng.choice(("prod", "stage", "test", "train", "demo"))
    return _repair("A duplicate address", f"Connection {name} was given another machine's address.", name,
                   f"{net}.12/24", f"{net}.21/24", ("net.troubleshoot", "net.inspect"),
                   ("Compare with the requirement.", "nmcli connection show.", "modify, then up.", "ipv4.addresses"))  # fmt: skip  # noqa: E501


def _lost(rng):
    net, name = _net(rng), rng.choice(("iscsi", "nfsnet", "metrics", "logging", "deploy"))
    live = _live("dummy0", f"{net}.5/24", ("net.troubleshoot",))
    stored = _profile(name, "ipv4.addresses", f"{net}.5/24", ("net.troubleshoot",), "the address is saved")
    return _task("Set up by hand", f"dummy0 must carry {net}.5/24. A colleague used `ip addr add`, and it vanished.",
                 (f"Create connection {name} so that dummy0 has {net}.5/24 now and after reboot.",),
                 ("net.troubleshoot", "net.ipv4"), [],
                 (_add(name, "dummy0", f"ipv4.method manual ipv4.addresses {net}.5/24"),),
                 (stored, live, survives(live)),
                 ("ip changes are temporary.", "NetworkManager stores profiles.", "Add one.", "nmcli connection add"),
                 constraints=(DUMMY,), wrong=(("checked only", ("ip -br a",), ()),))  # fmt: skip


def _wrong_name(rng):
    name, net = f"{rng.choice(('api', 'db', 'cache', 'queue', 'search'))}.lab.example", _net(rng)
    check = _hosts(f"{net}.30", name, ("net.resolution", "net.troubleshoot"))
    return _task("The name points at the old server", f"{name} moved to {net}.30.", (f"{name} resolves to {net}.30.",),
                 ("net.resolution", "net.troubleshoot"), [("hosts", f"{net}.9", name)],
                 (f"sudo sed -i 's/^{net}\\.9 /{net}.30 /' /etc/hosts",), (check, survives(check)),
                 ("Ask how the name resolves.", "getent hosts NAME.", "The first line wins.", "edit /etc/hosts"),
                 constraints=(), wrong=(("appended below", (f"echo '{net}.30 {name}' | sudo tee -a /etc/hosts",), ()),))  # fmt: skip  # noqa: E501


def _full(rng):
    net, name = _net(rng), rng.choice(("primary", "corp", "datanet", "secure", "bridge"))
    host = f"{name}{rng.randrange(2, 99)}.lab.example"
    far = f"172.{rng.randrange(16, 31)}.0.0/16"
    checks = (_hostname(host, ("net.hostname",)),
              _profile(name, "ipv4.addresses", f"{net}.40/24", ("net.ipv4",), "the address"),
              _profile(name, "ipv4.dns", f"{net}.53", ("net.resolution",), "the DNS server"),
              _route(f"{far} via {net}.254", ("net.routes",)),
              _live("dummy0", f"{net}.40/24", ("net.ipv4",)))  # fmt: skip
    return _task("Bring a server onto a network", "A server is being moved to a new network.",
                 (f"Host name {host}.", f"Connection {name} on dummy0: {net}.40/24, DNS {net}.53.",
                  f"Route {far} through {net}.254."),
                 ("net.hostname", "net.ipv4", "net.routes", "net.resolution"), [],
                 (f"sudo hostnamectl set-hostname {host}",
                  _add(name, "dummy0", f"ipv4.method manual ipv4.addresses {net}.40/24 ipv4.dns {net}.53",
                       f"ipv4.routes '{far} {net}.254'")),
                 (*checks, survives(checks[-1])),
                 ("Work through one requirement at a time.", "man nmcli-examples.", "One add command can do most.",
                  "hostnamectl ; nmcli connection add"), constraints=(DUMMY,))  # fmt: skip


def _host_and_name(rng):
    name = f"{rng.choice(('node', 'app', 'gw', 'log', 'ci'))}{rng.randrange(2, 99)}.lab.example"
    address = f"{_net(rng)}.15"
    named, looked = _hostname(name, ("net.hostname",)), _hosts(address, name, ("net.resolution",))
    return _task("A name for itself", "Applications must resolve the server's own new name.",
                 (f"The static host name is {name}.", f"It resolves to {address} from /etc/hosts."),
                 ("net.hostname", "net.resolution"), [],
                 (f"sudo hostnamectl set-hostname {name}", f"echo '{address} {name}' | sudo tee -a /etc/hosts"),
                 (named, looked, survives(named)),
                 ("Two separate settings.", "man hostnamectl and hosts.", "Do both.", "hostnamectl ; /etc/hosts"),
                 constraints=())  # fmt: skip


def _read(rng, title, what, command, value, settings):
    answer = f"/home/student/{what}.txt"
    check = c.text_contains(answer, value, f"the {what}", key="answer", area="Inspection", skills=("net.inspect",))
    device = [("nmcon", "records", "dummy0", settings, "yes")]
    return _task(title, "An interface was configured and the documentation is missing.",
                 (f"Write the {what} of connection records into {answer}.",), ("net.inspect",), device,
                 (f"{command} > {answer}",), (check,),
                 ("The system can tell you.", "nmcli connection show records.", "Pick the field.", "nmcli -g FIELD"),
                 constraints=(), wrong=(("a guess", (f"echo unknown > {answer}",), ("answer",)),))  # fmt: skip


def _read_route(rng):
    address = f"{_net(rng)}.{rng.randrange(2, 250)}/23"
    return _read(rng, "Which interface is it?", "interface", "nmcli -g connection.interface-name con show records",
                 "dummy0", address)  # fmt: skip


def _read_dns(rng):
    address = f"{_net(rng)}.{rng.randrange(2, 250)}/27"
    return _read(rng, "Recover a lost address", "address", "nmcli -g ipv4.addresses con show records", address,
                 address)  # fmt: skip


def _add_ipv6(rng):
    net, name = _net(rng), rng.choice(("legacy", "intra", "carrier", "ring", "spine"))
    six = f"fd00:{rng.randrange(1, 4000):x}::25/64"
    stored = _profile(name, "ipv6.addresses", six, ("net.ipv6",), "the IPv6 address")
    live = _live("dummy0", six, ("net.ipv6",))
    keep = _live("dummy0", f"{net}.25/24", ("net.ipv4",), key="keep")
    return _task("Add IPv6 to a working profile", f"Connection {name} has IPv4 only.",
                 (f"Add the static IPv6 address {six}.", "Keep the IPv4 address."), ("net.ipv6", "net.ipv4"),
                 [("nmcon", name, "dummy0", f"{net}.25/24", "yes")],
                 (f"sudo nmcli connection modify {name} ipv6.method manual ipv6.addresses {six}",
                  f"sudo nmcli connection up {name}"),
                 (stored, live, c.guard(keep), survives(live)),
                 ("The profile already exists.", "man nm-settings: ipv6.", "Method and address, then up.",
                  "ipv6.method manual ipv6.addresses"), constraints=(DUMMY,))  # fmt: skip


_BUILD = {
    "add-ipv6": _add_ipv6,
    "host-and-name": _host_and_name, "read-route": _read_route, "read-dns": _read_dns,
    "hostname": _set_hostname, "hosts-entry": _hosts_entry, "static-ipv4": _static4, "static-ipv6": _static6,
    "read-address": _read_address, "gateway-dns": _gateway_dns, "static-route": _static_route,
    "autoconnect": _autoconnect, "dual-stack": _dual, "second-address": _second_address,
    "wrong-prefix": _wrong_prefix, "wrong-address": _wrong_address, "lost-after-reboot": _lost,
    "wrong-name": _wrong_name, "full-profile": _full,
}  # fmt: skip
