"""SSH, NFS and autofs, against services on the same machine.

Loopback connections exercise the real client and server configuration, but they are not a second host, so
these exercises do not count as two-host evidence."""

import random

from .. import checks as c
from .accounts import survives
from .base import Exercise, Prompt, complete_solution, early

KEY = "remote"
TITLE = "SSH, NFS and autofs"
SCENARIOS = {
    1: ("key-login", "client-alias", "copy-file", "nfs-mount", "direct-map", "indirect-map", "no-root"),
    2: ("key-permissions", "alias-port-user", "sync-tree", "nfs-persist", "direct-repair", "wildcard-map",
        "no-password"),
    3: ("two-way-keys", "alias-key", "fetch-tree", "nfs-readonly", "direct-two", "indirect-repair", "harden-sshd"),
}  # fmt: skip
SITES = ("billing", "intranet", "warehouse", "reporting", "staging", "archive", "monitoring", "print")
PEOPLE = ("amira", "bjorn", "chen", "dalia", "emre", "farah", "goran", "hana")
CONCEPT = """SSH proves identity with a key pair: the private key stays with the client, the public key is listed in the
target account's authorized_keys. The server refuses keys whose files others can write. NFS makes a remote
directory mountable; autofs mounts it only when somebody uses it, as a map describes."""
EXAMPLE = """Task: let user kim log in to account svc with a key.

1. sudo -u kim ssh-keygen -t ed25519
2. sudo ssh-copy-id -i /home/kim/.ssh/id_ed25519.pub svc@localhost
3. sudo -u kim ssh svc@localhost id"""
PROMPTS = (
    Prompt("private", "Which half of a key pair must never be copied to the server?", "The private key.",
           ("I said the private key",)),  # fmt: skip
    Prompt("automount", "When does autofs mount a share?", "When a path under it is first accessed.",
           ("I said on access",)),  # fmt: skip
    Prompt("hard", "How would you check sshd's effective setting?", "`sshd -T` prints what is in force.",
           ("I named sshd -T",)),  # fmt: skip
)
PREDICTIONS = {
    1: "Before you type: which command will prove it works?",
    2: "Before you type: what should still work after a reboot?",
    3: "Before you type: list every requirement and how you will check each.",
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
        prompts=PROMPTS, template="single", example=EXAMPLE,
        manuals=("ssh(1)", "ssh_config(5)", "sshd_config(5)", "ssh-keygen(1)", "nfs(5)", "auto.master(5)",
                 "autofs(5)"),
        requires=("ssh", "sshd", "rsync", "mount.nfs", "automount"),
        packages=("openssh-server", "openssh-clients", "rsync", "nfs-utils", "autofs"), diagram={}, **parts,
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
        "verify": extra.pop("verify", (("sshd answers", "sshd -t"),)),
        **extra,
    }


# --- checks ------------------------------------------------------------------


def _login(source, target, skills, key="login"):
    return c.query("ssh-login", f"{source}:{target}", f"{source} can log in as {target} with a key, without a password",
                   target, lambda v: v == target, key=f"{key}:{source}:{target}", area="SSH access", skills=skills,
                   concept="key authentication", explanation="BatchMode refuses passwords, so only a key works.")  # fmt: skip  # noqa: E501


def _alias(user, alias, setting, value, skills):
    return c.query("ssh-alias", f"{user}:{alias}", f"For {user}, 'ssh {alias}' uses {setting} {value}",
                   f"{setting} {value}", lambda v: f"{setting} {value}" in v, key=f"alias:{setting}",
                   area="SSH client configuration", skills=skills, concept="ssh_config",
                   explanation="ssh -G NAME shows the settings that would be used.")  # fmt: skip


def _sshd(setting, value, skills=("ssh.server",), weight=2):
    return c.query("sshd", "", f"The SSH server has {setting} {value} in force", f"{setting} {value}",
                   lambda v: f"{setting} {value}" in v, key=f"sshd:{setting}", area="SSH server", skills=skills,
                   concept="sshd configuration", explanation="sshd -T shows what is in force.", weight=weight)  # fmt: skip  # noqa: E501


def _nfs(point, export, skills, options=(), key="mounted"):
    def judge(lines):
        rows = [x.split(" ") for x in lines]
        return any(r[0] == point and r[1].startswith("nfs") and r[2].endswith(":" + export)
                   and set(options) <= set(r[-1].split(",")) for r in rows)  # fmt: skip

    return c.query("mounts", "", f"{export} is mounted at {point}" + (f" ({','.join(options)})" if options else ""),
                   f"nfs {export} on {point}", judge, key=f"{key}:{point}", area="Mounted now", skills=skills,
                   concept="NFS mounts", explanation="findmnt -t nfs4 lists NFS mounts.")  # fmt: skip


def _nfs_fstab(point, export, skills, options=()):
    def judge(lines):
        rows = [x.split(" ") for x in lines]
        return any(r[1] == point and r[2].startswith("nfs") and r[0].endswith(":" + export)
                   and set(options) <= set(r[3].split(",")) for r in rows if len(r) > 3)  # fmt: skip

    return c.query("fstab", "", f"/etc/fstab mounts {export} at {point}", f"SERVER:{export} {point} nfs", judge,
                   key=f"fstab:{point}", area="Persistent configuration", skills=skills, concept="fstab",
                   explanation="SERVER:/path  /point  nfs  options  0 0")  # fmt: skip


def _auto(path, export, skills, key="auto"):
    parent = export.rsplit("/", 1)[0]
    server = "storage.lab.example:"

    def judge(lines):
        named = f"map {server}{export}" in lines or f"map {server}{parent}/&" in lines
        return f"mounted {export}" in lines and named and any(x.startswith("autofs ") for x in lines)

    return c.query("automount", path, f"Accessing {path} mounts {export} from storage.lab.example, through autofs",
                   f"{export} on access", judge, key=f"{key}:{path}", area="Automounting", skills=skills,
                   concept="autofs maps", explanation="The master map names the map file; the map names the server.")  # fmt: skip  # noqa: E501


def _file(path, word, skills, key="file"):
    return c.text_contains(path, word, "the copied content", key=key, area="Transfer", skills=skills)


# --- SSH ---------------------------------------------------------------------


def _two_users(rng):
    return rng.sample(PEOPLE, 2)


def _users(*names, **extra):
    return {"users": [{"name": n} for n in names], **extra}


def _keygen(source):
    return f"sudo -u {source} ssh-keygen -q -t ed25519 -N '' -f /home/{source}/.ssh/id_ed25519"


def _authorise(source, target):
    return (f"sudo install -d -m 700 -o {target} -g {target} /home/{target}/.ssh",
            f"sudo install -m 600 -o {target} -g {target} /home/{source}/.ssh/id_ed25519.pub "
            f"/home/{target}/.ssh/authorized_keys")  # fmt: skip


def _key_login(rng):
    a, b = _two_users(rng)
    check = _login(a, b, ("ssh.keys",))
    return _task("Log in with a key", f"{a} runs a job that logs in as {b}.",
                 (f"{a} can run 'ssh {b}@localhost' without a password.",), ("ssh.keys",), _users(a, b),
                 (_keygen(a), *_authorise(a, b)), (check, survives(check)),
                 ("A key pair, then the public half on the target.", "man ssh-keygen, ssh-copy-id.",
                  "authorized_keys in the target's .ssh.", "ssh-keygen ; ssh-copy-id"))  # fmt: skip


def _key_permissions(rng):
    a, b = _two_users(rng)
    setup = _users(a, b, steps=[["sshkey", a, b], ["chmod", "666", f"/home/{b}/.ssh/authorized_keys"]])
    return _task("The key is ignored", f"{a} has a key installed for {b}, yet SSH asks for a password.",
                 (f"{a} can log in as {b} with the existing key.",), ("ssh.keys", "ssh.server"), setup,
                 (f"sudo chmod 600 /home/{b}/.ssh/authorized_keys",), (_login(a, b, ("ssh.keys",)),),
                 ("The server checks who may write these files.", "journalctl -u sshd.", "Look at the modes.",
                  "chmod 600 authorized_keys"), wrong=(("looked", (f"sudo ls -la /home/{b}/.ssh",), ()),))  # fmt: skip


def _two_way(rng):
    a, b = _two_users(rng)
    one, two = _login(a, b, ("ssh.keys",)), _login(b, a, ("ssh.keys",))
    return _task("Keys in both directions", f"Two service accounts, {a} and {b}, copy data to each other.",
                 (f"{a} can log in as {b} without a password.", f"{b} can log in as {a} without a password."),
                 ("ssh.keys",), _users(a, b),
                 (_keygen(a), _keygen(b), *_authorise(a, b), *_authorise(b, a)), (one, two, survives(two)),
                 ("Each side needs its own pair.", "ssh-keygen as each user.", "Install each public key.",
                  "two key pairs, two authorized_keys"))  # fmt: skip


def _config(user, body):
    return (f"sudo -u {user} mkdir -p -m 700 /home/{user}/.ssh",
            f"printf '{body}' | sudo -u {user} tee /home/{user}/.ssh/config")  # fmt: skip


def _client_alias(rng):
    user, alias = rng.choice(PEOPLE), rng.choice(("build", "vault", "mirror", "depot", "gate"))
    check = _alias(user, alias, "hostname", "storage.lab.example", ("ssh.client",))
    return _task("A short name for a server", f"{user} types a long host name all day.",
                 (f"For {user}, 'ssh {alias}' connects to storage.lab.example.",), ("ssh.client",), _users(user),
                 _config(user, f"Host {alias}\\n  HostName storage.lab.example\\n"), (check, survives(check)),
                 ("The client has a per-user file.", "man ssh_config.", "Host and HostName.", "~/.ssh/config"))  # fmt: skip  # noqa: E501


def _alias_port(rng):
    user, alias, other = rng.choice(PEOPLE), rng.choice(("edge", "core", "relay", "hub")), "operator"
    port = rng.choice((2022, 2222, 2200))
    checks = (_alias(user, alias, "hostname", "storage.lab.example", ("ssh.client",)),
              _alias(user, alias, "user", other, ("ssh.client",)),
              _alias(user, alias, "port", str(port), ("ssh.client",)))  # fmt: skip
    body = f"Host {alias}\\n  HostName storage.lab.example\\n  User {other}\\n  Port {port}\\n"
    return _task("Client settings for one host", f"{user} needs fixed settings for a server.",
                 (f"'ssh {alias}' for {user}: host storage.lab.example, user {other}, port {port}.",),
                 ("ssh.client",), _users(user), _config(user, body), (*checks, survives(checks[-1])),
                 ("All three go under one Host block.", "man ssh_config.", "HostName, User, Port.", "~/.ssh/config"))  # fmt: skip  # noqa: E501


def _alias_key(rng):
    a, b = _two_users(rng)
    alias = rng.choice(("deploy", "release", "sync", "report"))
    body = f"Host {alias}\\n  HostName localhost\\n  User {b}\\n  IdentityFile ~/.ssh/id_deploy\\n"
    checks = (_alias(a, alias, "user", b, ("ssh.client",)),
              _alias(a, alias, "identityfile", "~/.ssh/id_deploy", ("ssh.client",)))  # fmt: skip
    return _task("A key for one purpose", f"{a} must use a separate key when connecting as {b}.",
                 (f"'ssh {alias}' for {a} uses user {b}, host localhost and the key ~/.ssh/id_deploy.",
                  "That key exists."), ("ssh.client", "ssh.keys"), _users(a, b),
                 (*_config(a, body), f"sudo -u {a} ssh-keygen -q -t ed25519 -N '' -f /home/{a}/.ssh/id_deploy"),
                 (*checks, c.is_type(f"/home/{a}/.ssh/id_deploy", "file", area="Keys", skills=("ssh.keys",))),
                 ("IdentityFile selects a key.", "man ssh_config.", "ssh-keygen -f names the file.", "IdentityFile"))  # fmt: skip  # noqa: E501


def _transfer(title, scenario, requirements, a, b, steps, command, checks):
    setup = _users(a, b, steps=[["sshkey", a, b], *steps])
    return _task(title, scenario, requirements, ("ssh.transfer",), setup, (command,), checks,
                 ("scp and rsync use SSH.", "man scp, rsync.", "A key is already installed.",
                  "scp FILE user@host:PATH"), wrong=(("listed only", (f"sudo -u {a} ssh -o StrictHostKeyChecking=no {b}@localhost ls",), ()),))  # fmt: skip  # noqa: E501


def _copy_file(rng):
    a, b = _two_users(rng)
    name = rng.choice(("notice", "summary", "manifest", "inventory"))
    return _transfer("Copy a file over SSH", f"{a} must deliver a file to {b}'s account.",
                     (f"Copy /srv/outbox/{name}.txt to /home/{b}/{name}.txt over SSH as {a}.",), a, b,
                     [["export", "/srv/exports/outbox"]],
                     f"sudo -u {a} scp -o StrictHostKeyChecking=no /srv/exports/outbox/readme.txt {b}@localhost:{name}.txt",  # noqa: E501
                     (_file(f"/home/{b}/{name}.txt", "Exported data.", ("ssh.transfer",)),))  # fmt: skip


def _sync_tree(rng):
    a, b = _two_users(rng)
    return _transfer("Synchronise a directory", f"{a} mirrors a directory into {b}'s account.",
                     (f"/home/{b}/mirror holds a copy of /srv/exports/site, transferred over SSH.",), a, b,
                     [["export", "/srv/exports/site"]],
                     f"sudo -u {a} rsync -a -e 'ssh -o StrictHostKeyChecking=no' /srv/exports/site/ {b}@localhost:mirror/",  # noqa: E501
                     (_file(f"/home/{b}/mirror/readme.txt", "Exported data.", ("ssh.transfer",)),))  # fmt: skip


def _fetch_tree(rng):
    a, b = _two_users(rng)
    return _transfer("Fetch a directory", f"{a} needs {b}'s reports, which only {b} can read.",
                     (f"Copy the directory reports from {b}'s account to /home/{a}/reports over SSH.",), a, b,
                     [],
                     f"sudo -u {b} sh -c 'mkdir -p ~/reports; echo Quarter > ~/reports/q1.txt' && "
                     f"sudo -u {a} scp -r -o StrictHostKeyChecking=no {b}@localhost:reports /home/{a}/",
                     (_file(f"/home/{a}/reports/q1.txt", "Quarter", ("ssh.transfer",)),))  # fmt: skip


def _sshd_task(title, scenario, settings, steps):
    checks = tuple(_sshd(k.lower(), v) for k, v in settings)
    lines = "".join(f"{k} {v}\\n" for k, v in settings)
    return _task(title, scenario, tuple(f"{k} is {v}." for k, v in settings), ("ssh.server",), {"steps": steps},
                 (f"printf '{lines}' | sudo tee /etc/ssh/sshd_config.d/01-exercise.conf", "sudo systemctl reload sshd"),
                 (*checks, survives(checks[0])),
                 ("Server settings live in /etc/ssh.", "man sshd_config.",
                  "Files in sshd_config.d are read first; the first value wins.", "sshd -T shows the result"),
                 wrong=(("no change", ("sudo sshd -T | head -3",), ()),))  # fmt: skip


def _no_root(rng):
    return _sshd_task("No root logins", "root must not log in over SSH at all.", (("PermitRootLogin", "no"),),
                      [["sshd", "PermitRootLogin", "yes"]])  # fmt: skip


def _no_password(rng):
    return _sshd_task("Keys only", "Password logins over SSH must be refused.", (("PasswordAuthentication", "no"),),
                      [["sshd", "PasswordAuthentication", "yes"]])  # fmt: skip


def _harden(rng):
    tries = str(rng.randrange(2, 5))
    return _sshd_task("Harden the SSH server", "An audit asks for tighter settings.",
                      (("PermitRootLogin", "no"), ("MaxAuthTries", tries), ("X11Forwarding", "no")),
                      [["sshd", "X11Forwarding", "yes"]])  # fmt: skip


# --- NFS and autofs ----------------------------------------------------------


def _export(rng):
    name = rng.choice(("projects", "media", "homes", "tools", "data", "scans"))
    return name, f"/srv/exports/{name}"


def _served(*exports):
    steps = [["export", e] for e in exports]
    return {"steps": steps}


def _fstab_line(export, point, options="defaults"):
    return (f"sudo mkdir -p {point}", f"echo 'storage.lab.example:{export} {point} nfs {options} 0 0' | sudo tee -a /etc/fstab",  # noqa: E501
            "sudo systemctl daemon-reload", f"sudo mount {point}")  # fmt: skip


def _nfs_task(title, scenario, requirements, skills, export, point, reference, checks, steps=None):
    return _task(title, scenario, requirements, skills, steps or _served(export), reference, checks,
                 ("The server is storage.lab.example.", "man nfs, fstab.", "showmount -e lists exports.",
                  f"mount -t nfs storage.lab.example:{export} {point}"),
                 verify=(("the server exports", "exportfs -v >/dev/null"),))  # fmt: skip


def _nfs_mount(rng):
    name, export = _export(rng)
    point = f"/mnt/{name}"
    check = _nfs(point, export, ("nfs.mount",))
    return _nfs_task("Mount an NFS share", "A server on the network exports a directory.",
                     (f"Mount storage.lab.example:{export} at {point}.",), ("nfs.mount",), export, point,
                     (f"sudo mkdir -p {point}", f"sudo mount -t nfs storage.lab.example:{export} {point}"), (check,))  # fmt: skip  # noqa: E501


def _nfs_persist(rng):
    name, export = _export(rng)
    point = f"/mnt/{name}"
    live, listed = _nfs(point, export, ("nfs.mount",)), _nfs_fstab(point, export, ("nfs.mount",))
    return _nfs_task("A permanent NFS mount", "The share is needed after every reboot.",
                     (f"storage.lab.example:{export} is mounted at {point} now and at boot.",), ("nfs.mount",), export,
                     point, _fstab_line(export, point, "_netdev"), (live, listed, survives(live)))  # fmt: skip


def _nfs_readonly(rng):
    name, export = _export(rng)
    point = f"/srv/{name}"
    live, listed = _nfs(point, export, ("nfs.mount",), ("ro",)), _nfs_fstab(point, export, ("nfs.mount",), ("ro",))
    return _nfs_task("Read-only for the clients", "The share must never be written from this host.",
                     (f"storage.lab.example:{export} at {point}, read-only, now and at boot.",), ("nfs.mount",), export,
                     point, _fstab_line(export, point, "ro,_netdev"), (live, listed, survives(live)))  # fmt: skip


def _autofs(master, mapfile, line):
    return (f"echo '{master} /etc/auto.{mapfile}' | sudo tee /etc/auto.master.d/{mapfile}.autofs",
            f"echo '{line}' | sudo tee /etc/auto.{mapfile}", "sudo systemctl enable --now autofs",
            "sudo systemctl restart autofs")  # fmt: skip


def _auto_task(title, scenario, requirements, skill, steps, reference, checks, extra=()):
    enabled = c.unit_enabled("autofs.service", area="Boot state", skills=(skill,))
    # Left out: the last two commands. Without them autofs neither runs nor starts at boot.
    return _task(title, scenario, requirements, (skill,), steps, reference, (*checks, enabled, survives(checks[0])),
                 ("autofs has a master map and map files.", "man auto.master, autofs.",
                  "Enable and restart autofs.", "/etc/auto.master.d/NAME.autofs"),
                 wrong=early(reference, 2), verify=(("the server exports", "exportfs -v >/dev/null"),), **dict(extra))  # fmt: skip  # noqa: E501


def _direct(rng):
    name, export = _export(rng)
    point = f"/mnt/auto-{name}"
    return _auto_task("A direct map", "A share should mount only when used.",
                      (f"Accessing {point} mounts storage.lab.example:{export}.", "autofs starts at boot."),
                      "autofs.direct", _served(export),
                      _autofs("/-", name, f"{point} -rw storage.lab.example:{export}"),
                      (_auto(point, export, ("autofs.direct",)),))  # fmt: skip


def _direct_repair(rng):
    name, export = _export(rng)
    point = f"/mnt/{name}-data"
    return _auto_task("The map does not work", f"/etc/auto.{name} is wrong: {point} never mounts.",
                      (f"Accessing {point} mounts storage.lab.example:{export}.", "autofs starts at boot."),
                      "autofs.direct",
                      {"steps": [["export", export],
                                 ["automap", name, "/-", f"{point} -rw storage.lab.example:/srv/nothing"]]},
                      (f"echo '{point} -rw storage.lab.example:{export}' | sudo tee /etc/auto.{name}",
                       "sudo systemctl enable --now autofs", "sudo systemctl restart autofs"),
                      (_auto(point, export, ("autofs.direct",)),))  # fmt: skip


def _direct_two(rng):
    one, two = rng.sample(("reports", "builds", "logs", "assets", "queue"), 2)
    a, b = f"/srv/exports/{one}", f"/srv/exports/{two}"
    return _auto_task("Two shares on demand", "Two shares are needed, each only when used.",
                      (f"/mnt/{one} mounts storage.lab.example:{a} on access.",
                       f"/mnt/{two} mounts storage.lab.example:{b} on access.", "autofs starts at boot."),
                      "autofs.direct", _served(a, b),
                      ("echo '/- /etc/auto.both' | sudo tee /etc/auto.master.d/both.autofs",
                          f"printf '/mnt/{one} -rw storage.lab.example:{a}\\n/mnt/{two} -rw storage.lab.example:{b}\\n' | sudo tee /etc/auto.both",  # noqa: E501
                          "sudo systemctl enable --now autofs", "sudo systemctl restart autofs"),
                      (_auto(f"/mnt/{one}", a, ("autofs.direct",)), _auto(f"/mnt/{two}", b, ("autofs.direct",))))  # fmt: skip  # noqa: E501


def _indirect(rng):
    name, export = _export(rng)
    base = "/mnt/shares"
    return _auto_task("An indirect map", f"Shares are to appear below {base}.",
                      (f"Accessing {base}/{name} mounts storage.lab.example:{export}.", "autofs starts at boot."),
                      "autofs.indirect", _served(export),
                      _autofs(base, "shares", f"{name} -rw storage.lab.example:{export}"),
                      (_auto(f"{base}/{name}", export, ("autofs.indirect",)),))  # fmt: skip


def _indirect_repair(rng):
    name, export = _export(rng)
    base = "/mnt/remote"
    return _auto_task("The key is wrong", f"{base}/{name} should mount a share but does not exist.",
                      (f"Accessing {base}/{name} mounts storage.lab.example:{export}.", "autofs starts at boot."),
                      "autofs.indirect",
                      {"steps": [["export", export],
                                 ["automap", "remote", base, f"old{name} -rw storage.lab.example:{export}"]]},
                      (f"echo '{name} -rw storage.lab.example:{export}' | sudo tee /etc/auto.remote",
                       "sudo systemctl enable --now autofs", "sudo systemctl restart autofs"),
                      (_auto(f"{base}/{name}", export, ("autofs.indirect",)),))  # fmt: skip


def _wildcard(rng):
    one, two = rng.sample(PEOPLE, 2)
    base = "/mnt/homes"
    a, b = f"/srv/exports/homes/{one}", f"/srv/exports/homes/{two}"
    return _auto_task("A wildcard map", f"Each person's directory must appear below {base} without listing them.",
                      (f"{base}/NAME mounts storage.lab.example:/srv/exports/homes/NAME.", "autofs starts at boot."),
                      "autofs.indirect", _served(a, b),
                      _autofs(base, "homes", "* -rw storage.lab.example:/srv/exports/homes/&"),
                      (_auto(f"{base}/{one}", a, ("autofs.indirect",)), _auto(f"{base}/{two}", b, ("autofs.indirect",))))  # fmt: skip  # noqa: E501


_BUILD = {
    "key-login": _key_login, "client-alias": _client_alias, "copy-file": _copy_file, "nfs-mount": _nfs_mount,
    "direct-map": _direct, "indirect-map": _indirect, "no-root": _no_root, "key-permissions": _key_permissions,
    "alias-port-user": _alias_port, "sync-tree": _sync_tree, "nfs-persist": _nfs_persist,
    "direct-repair": _direct_repair, "wildcard-map": _wildcard, "no-password": _no_password,
    "two-way-keys": _two_way, "alias-key": _alias_key, "fetch-tree": _fetch_tree, "nfs-readonly": _nfs_readonly,
    "direct-two": _direct_two, "indirect-repair": _indirect_repair, "harden-sshd": _harden,
}  # fmt: skip
