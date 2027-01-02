"""What is put inside a lab machine: a small agent and the exercise's starting state.

The application never sends commands. It sends a description (users, directories,
files, volumes) which is validated here field by field and rendered into a fixed
script. No value can add a command: names and paths match strict patterns and file
contents travel base64-encoded.
"""

import base64
import gzip
import json
import re
from pathlib import Path

from .errors import LabdError

CHANNEL = "org.rhcsa.lab.0"
ACCOUNT = re.compile(r"[a-z][a-z0-9_-]{0,30}\Z")
PATH = re.compile(r"/(srv|data|mnt|opt/lab|var/lab)(/[a-z0-9][a-z0-9._-]{0,40}){1,5}\Z")
MODE = re.compile(r"[0-7]{3,4}\Z")
COMMAND = re.compile(r"[a-z][a-z0-9._-]{0,30}\Z")
ACL = re.compile(r"(d:)?(([ug]:[a-z][a-z0-9_-]{0,30}:)|m::)[r-][w-][x-]\Z")
MEMBER = re.compile(r"[a-z0-9][a-z0-9._-]{0,30}(/[a-z0-9][a-z0-9._-]{0,30}){0,3}\Z")
MARKER = re.compile(r"[a-z0-9-]{1,30}\Z")
#: Wider than PATH: grading may look at these, setup may not write there.
SEEN = re.compile(
    r"/(srv|data|mnt|opt/lab|var/lab|etc/skel|etc/profile\.d|home)(/\.?[A-Za-z0-9][A-Za-z0-9._-]{0,40}){1,5}\Z"
)
COMMENT = re.compile(r"[A-Za-z0-9 ._-]{0,60}\Z")
SECRET = re.compile(r"[A-Za-z0-9._-]{6,40}\Z")
SHELLS = ("/bin/bash", "/sbin/nologin", "/bin/sh")
SUDO_LINE = re.compile(
    r"%?[a-z][a-z0-9_-]{0,30} ALL=\(root\) (NOPASSWD: )?(/usr/(s)?bin/[a-z0-9_-]{1,30}( [a-z0-9_-]{1,30}){0,3})(, /usr/(s)?bin/[a-z0-9_-]{1,30}( [a-z0-9_-]{1,30}){0,3}){0,3}\Z"  # noqa: E501
)
UNIT_NAME = re.compile(
    r"(lab-[a-z0-9-]{1,30}\.(service|timer|target)|(chronyd|crond|atd|firewalld|rsyslog|tuned|sshd)\.service)\Z"
)
WORD = re.compile(r"[a-z][a-z0-9_-]{0,30}\Z")
LINE = re.compile(r"[A-Za-z0-9 ._:/=-]{1,80}\Z")
ARGUMENT = re.compile(r"[A-Za-z0-9 ._/-]{0,60}\Z")
NICE = re.compile(r"-?1?[0-9]\Z")
#: Read-only questions the collector can answer, and what their one argument may look like.
QUERIES = {
    "unit": UNIT_NAME,
    "target": None,
    "tuned": None,
    "tuned-recommend": None,
    "proc": WORD,
    "journal-disk": None,
    "journal-conf": re.compile(r"(Storage|SystemMaxUse)\Z"),
    "kargs": None,
    "deps": UNIT_NAME,
    "exec": UNIT_NAME,
    "syslog": re.compile(r"local[0-7]\Z"),
}

ENTRIES = ("none", "uuid", "path", "wrong-fs", "read-only")
RESERVED = {"root", "student", "wheel", "sudo", "bin", "daemon", "adm", "mail", "sshd", "nobody", "users"}
MAX_CONTENT = 4000
PORTS = {"serial": "ttyS0", "tab1": "hvc0", "tab2": "hvc1"}

AGENT = r"""#!/usr/bin/bash
# Answers the lab host: window size, setup status, and fact collection for grading.
port=/dev/virtio-ports/__CHANNEL__
until [ -e "$port" ]; do sleep 0.5; done
exec 3<>"$port"
# The port stays open for good: anything sent to a closed virtio port is silently lost.
while :; do
  # Fails at once while the host is not connected.
  if ! IFS=' ' read -r cmd tty rows cols <&3; then sleep 0.2; continue; fi
  case "$cmd" in
    resize) [[ $tty =~ ^(ttyS0|hvc0|hvc1)$ && $rows =~ ^[0-9]{1,3}$ && $cols =~ ^[0-9]{1,3}$ ]] &&
      stty -F "/dev/$tty" rows "$rows" cols "$cols" && echo ok >&3 ;;
    status) printf 'status %s\n' "$(cat /var/lib/rhcsa-lab/setup 2>/dev/null || echo pending)" >&3 ;;
    # tty is the request id and rows the collector. Only the host can write to this port.
    collect) [[ $tty =~ ^[0-9a-f]{16}$ && $rows =~ ^[A-Za-z0-9+/=]+$ ]] &&
      printf 'facts %s %s\n' "$tty" "$(printf %s "$rows" | base64 -d | gzip -d |
        timeout 90 python3 -I - 2>/dev/null | gzip | base64 -w0)" >&3 ;;
  esac
done
""".replace("__CHANNEL__", CHANNEL)

UNIT = """[Unit]
Description=Lab terminal size and setup status

[Service]
ExecStart=/usr/bin/bash /usr/local/lib/rhcsa-lab/agent.sh
Restart=always

[Install]
WantedBy=multi-user.target
"""

BOOT = """#!/usr/bin/bash
mkdir -p /var/lib/rhcsa-lab
systemctl daemon-reload
systemctl enable --now rhcsa-lab-agent.service serial-getty@hvc0.service serial-getty@hvc1.service
bash /usr/local/lib/rhcsa-lab/setup.sh
touch /etc/cloud/cloud-init.disabled
"""


def _bad(what):
    raise LabdError("invalid", f"Invalid exercise setup: {what}")


def _match(pattern, value, what):
    if not isinstance(value, str) or not pattern.match(value) or ".." in value:
        _bad(what)
    return value


def _account(value, what, allow_root=False):
    """allow_root also permits the learner's own account as the owner of exercise files."""
    _match(ACCOUNT, value, what)
    if value in RESERVED and not (allow_root and value in ("root", "student")):
        _bad(f"{what} is reserved")
    return value


def _keys(item, required, optional=()):
    if not isinstance(item, dict) or not set(required) <= set(item) <= set(required) | set(optional):
        _bad("unexpected or missing field")
    return item


def _list(spec, key, limit=12):
    value = spec.get(key, [])
    if not isinstance(value, list) or len(value) > limit:
        _bad(key)
    return value


def _number(value, low, high, what):
    if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
        _bad(what)
    return value


def _unit_file(name, program, extra=""):
    return (
        f"printf '%s\\n' '[Unit]' 'Description=Lab service {name}' {extra}'[Service]' 'ExecStart={program}' "
        f"'[Install]' 'WantedBy=multi-user.target' > /etc/systemd/system/{name}; systemctl daemon-reload"
    )


def _step(step) -> list[str]:
    """One named preparation. The words are checked; the commands are fixed here."""
    if not isinstance(step, list) or not step or not all(isinstance(w, str) for w in step):
        _bad("step")
    verb, args = step[0], step[1:]

    def unit(v):
        return _match(UNIT_NAME, v, "unit name")

    def word(v):
        return _match(WORD, v, "word")

    if verb in ("enable", "disable", "start", "stop", "mask") and len(args) == 1:
        return [f"systemctl {verb} {unit(args[0])}"]
    if verb == "service" and len(args) == 2 and args[1] in ("good", "broken"):
        name = unit(args[0])
        program = "/usr/bin/sleep infinity" if args[1] == "good" else "/usr/local/bin/lab-missing"
        return [_unit_file(name, program)]
    if verb == "process" and len(args) == 2:
        marker, nice = word(args[0]), _match(NICE, args[1], "nice value")
        return [
            f"systemd-run -q --unit=lab-proc-{marker} --nice={nice} /usr/bin/bash -c 'exec -a {marker} sleep infinity'"
        ]
    if verb == "target" and args in (["multi-user"], ["graphical"]):
        return [f"systemctl set-default -q {args[0]}.target"]
    if (
        verb == "tuned"
        and len(args) == 1
        and args[0] in ("balanced", "powersave", "throughput-performance", "virtual-guest")
    ):
        return [f"tuned-adm profile {args[0]}"]
    if verb == "logger" and len(args) == 2:
        return [f"logger -t {word(args[0])} '{_match(LINE, args[1], 'message')}'"]
    if verb == "journald" and len(args) == 2 and args[0] in ("Storage", "SystemMaxUse"):
        value = _match(WORD, args[1].lower(), "value") and args[1]
        return [
            "mkdir -p /etc/systemd/journald.conf.d",
            f"printf '[Journal]\\n{args[0]}={value}\\n' > /etc/systemd/journald.conf.d/50-lab.conf",
            "systemctl restart systemd-journald",
        ]
    if verb == "karg" and len(args) == 1:
        return [f"grubby --update-kernel=ALL --args={word(args[0])}=1"]
    if verb == "rsyslog-broken" and len(args) == 2 and re.fullmatch(r"local[0-7]", args[0]):
        return [
            f"echo '{args[0]}.crit /var/log/lab-{word(args[1])}.log' > /etc/rsyslog.d/lab-{word(args[1])}.conf",
            "systemctl restart rsyslog",
        ]
    _bad("step")


def _query(item):
    if not isinstance(item, list) or len(item) != 2 or item[0] not in QUERIES:
        _bad("query")
    shape = QUERIES[item[0]]
    if shape is None:
        if item[1] != "":
            _bad("query")
        return [item[0], ""]
    return [item[0], _match(shape, item[1], "query argument")]


def _script(item):
    _keys(item, ("path", "args"))
    args = item["args"]
    if not isinstance(args, list) or len(args) > 5:
        _bad("script arguments")
    return {"path": _match(PATH, item["path"], "path"), "args": [_match(ARGUMENT, a, "argument") for a in args]}


def setup_script(spec: dict, disks: list[str]) -> str:
    """Render a validated description into the script that prepares the machine."""
    known = {
        "requires",
        "groups",
        "users",
        "dirs",
        "files",
        "volumes",
        "swaps",
        "archives",
        "hardlinks",
        "sudoers",
        "umask",
        "defaults",
        "steps",
    }
    if not isinstance(spec, dict) or not set(spec) <= known:
        _bad("unknown section")
    lines = []
    for command in _list(spec, "requires", 30):
        _match(COMMAND, command, "required command")
        lines.append(f"command -v {command} >/dev/null || {{ status missing {command}; exit 0; }}")
    for group in _list(spec, "groups"):
        lines.append(f"groupadd {_account(group, 'group name')}")
    for user in _list(spec, "users"):
        _keys(user, ("name",), ("groups", "uid", "shell", "comment", "password", "locked", "expired", "max_days"))
        groups = [_account(g, "group name") for g in _list(user, "groups")]
        name = _account(user["name"], "user name")
        extra = f" -G {','.join(groups)}" if groups else ""
        if "uid" in user:
            extra += f" -u {_number(user['uid'], 1000, 59999, 'uid')}"
        if "shell" in user:
            if user["shell"] not in SHELLS:
                _bad("shell")
            extra += f" -s {user['shell']}"
        if "comment" in user:
            extra += f" -c '{_match(COMMENT, user['comment'], 'comment')}'"
        lines.append(f"useradd -m{extra} {name}")
        if "password" in user:
            lines.append(f"echo '{name}:{_match(SECRET, user['password'], 'password')}' | chpasswd")
        if "max_days" in user:
            lines.append(f"chage -M {_number(user['max_days'], 1, 99999, 'max days')} {name}")
        if user.get("expired"):
            lines.append(f"chage -E 2000-01-01 {name}")
        if user.get("locked"):
            lines.append(f"usermod -L {name}")
    for kind in ("dirs", "files"):
        for item in _list(spec, kind):
            _keys(item, ("path", "owner", "group", "mode"), ("content", "acl") if kind == "files" else ("acl",))
            path = _match(PATH, item["path"], "path")
            owner = _account(item["owner"], "owner", allow_root=True)
            group = _account(item["group"], "group", allow_root=True)
            mode = _match(MODE, item["mode"], "mode")
            if kind == "dirs":
                lines.append(f"mkdir -p {path}")
            else:
                content = item.get("content", "")
                if not isinstance(content, str) or len(content) > MAX_CONTENT:
                    _bad("file content")
                encoded = base64.b64encode(content.encode()).decode()
                lines.append(f"mkdir -p {path.rsplit('/', 1)[0]}")
                lines.append(f"printf %s '{encoded}' | base64 -d > {path}")
            lines.append(f"chown {owner}:{group} {path}")
            lines.append(f"chmod {int(mode, 8):05o} {path}")
            entries = [_match(ACL, e, "ACL entry") for e in _list(item, "acl", 6)]
            for entry in entries:  # names a person, so the same rules as other accounts
                if not entry.removeprefix("d:").startswith("m::"):
                    _account(entry.removeprefix("d:").split(":")[1], "ACL name")
            if entries:
                lines.append(f"setfacl -m {','.join(entries)} {path}")
    for item in _list(spec, "archives", 3):  # a gzip-compressed tar of a few small text files
        _keys(item, ("path", "owner", "members"))
        path = _match(PATH, item["path"], "path")
        owner = _account(item["owner"], "owner", allow_root=True)
        lines.append("stage=$(mktemp -d)")
        for member in _list(item, "members", 8):
            _keys(member, ("name", "content"))
            name = _match(MEMBER, member["name"], "archive member")
            if not isinstance(member["content"], str) or len(member["content"]) > MAX_CONTENT:
                _bad("member content")
            encoded = base64.b64encode(member["content"].encode()).decode()
            lines.append(f"mkdir -p $(dirname $stage/{name})")
            lines.append(f"printf %s '{encoded}' | base64 -d > $stage/{name}")
        lines.append(f"tar -czf {path} -C $stage .")
        lines.append(f"chown {owner}: {path}")
        lines.append("rm -rf $stage")
    for item in _list(spec, "hardlinks", 4):
        _keys(item, ("source", "name"))
        lines.append(f"ln {_match(PATH, item['source'], 'path')} {_match(PATH, item['name'], 'path')}")
    for item in _list(spec, "sudoers", 3):
        _keys(item, ("name", "line"))
        name = _account(item["name"], "sudoers file")
        line = _match(SUDO_LINE, item["line"], "sudo rule")
        lines.append(f"echo '{line}' > /etc/sudoers.d/{name}; chmod 440 /etc/sudoers.d/{name}; visudo -cq")
    if "umask" in spec:
        _keys(spec["umask"], ("user", "value"))
        user = _account(spec["umask"]["user"], "user name")
        value = _match(MODE, spec["umask"]["value"], "umask")
        lines.append(f"echo 'umask {value}' >> /home/{user}/.bashrc")
    for item in _list(spec, "defaults", 3):
        _keys(item, ("key", "value"))
        if item["key"] not in ("PASS_MAX_DAYS", "PASS_MIN_DAYS", "PASS_WARN_AGE", "UMASK"):
            _bad("default")
        value = (
            _match(MODE, str(item["value"]), "default value")
            if item["key"] == "UMASK"
            else _number(item["value"], 0, 99999, "default value")
        )
        lines.append(
            f"sed -i '/^{item['key']}[[:space:]]/d' /etc/login.defs; echo '{item['key']} {value}' >> /etc/login.defs"
        )
    for step in _list(spec, "steps", 16):
        lines += _step(step)
    lines += _volumes(spec.get("volumes", {}), disks)
    for item in _list(spec, "swaps", 2):  # a swap volume that is made ready but not used
        _keys(item, ("group", "name", "size_mib"))
        group = _account(item["group"], "volume group name")
        name = _account(item["name"], "volume name")
        size = _number(item["size_mib"], 32, 4000, "swap size")
        lines.append(f"lvcreate -q -y -W y -n {name} -L {size}M {group}")
        lines.append(f"mkswap -q /dev/{group}/{name}")
    body = "\n".join(lines)
    return f"""#!/usr/bin/bash
set -Eeuo pipefail
mkdir -p /var/lib/rhcsa-lab
status() {{ echo "$*" > /var/lib/rhcsa-lab/setup; }}
trap 'status failed at step $LINENO' ERR
status running
{body}
sync
status ok
"""


def _volumes(spec, disks):
    if not isinstance(spec, dict) or not set(spec) <= {"groups", "volumes", "extend"}:
        _bad("volumes")
    lines = []
    inactive = []
    for group in _list(spec, "groups", 4):
        _keys(group, ("name", "disks"), ("active",))
        name = _account(group["name"], "volume group name")
        devices = []
        for disk in _list(group, "disks", 4):
            if disk not in disks:
                _bad("volume group uses a disk the machine does not have")
            devices.append(f"/dev/disk/by-id/virtio-{disk}")
        if not devices:
            _bad("a volume group needs a disk")
        lines.append(f"pvcreate -q {' '.join(devices)}")
        lines.append(f"vgcreate -q {name} {' '.join(devices)}")
        if not group.get("active", True):
            inactive.append(name)
    for volume in _list(spec, "volumes", 6):
        _keys(volume, ("group", "name", "size_mib", "fs", "mount", "persist"), ("mounted", "entry", "marker"))
        group = _account(volume["group"], "volume group name")
        name = _account(volume["name"], "volume name")
        size = _number(volume["size_mib"], 32, 20000, "volume size")
        fs = volume["fs"]
        if fs not in ("xfs", "ext4"):
            _bad("file system")
        mount = _match(PATH, volume["mount"], "mount point")
        entry = volume.get("entry", "uuid" if volume["persist"] else "none")
        if entry not in ENTRIES:
            _bad("fstab entry")
        marker = _match(MARKER, volume["marker"], "marker") if "marker" in volume else ""
        device = f"/dev/{group}/{name}"
        lines.append(f"lvcreate -q -y -W y -n {name} -L {size}M {group}")
        lines.append(f"mkfs.{fs} -q {device}")
        lines.append(f"mkdir -p {mount}")
        if entry != "none":
            source = device if entry == "path" else f"UUID=$(blkid -s UUID -o value {device})"
            kind = {"xfs": "ext4", "ext4": "xfs"}[fs] if entry == "wrong-fs" else fs
            options = "ro" if entry == "read-only" else "defaults"
            lines.append(f'echo "{source} {mount} {kind} {options} 0 0" >> /etc/fstab')
            lines.append("systemctl daemon-reload")
        lines.append(f"mount {device} {mount}")
        lines.append(f"echo 'Exercise data: keep me.' > {mount}/important.txt")
        if marker:
            lines.append(f"echo 'Belongs to: {marker}' >> {mount}/important.txt")
        if not volume.get("mounted", True):
            lines.append(f"umount {mount}")
        elif entry == "read-only":
            lines.append(f"mount -o remount,ro {mount}")
    for extension in _list(spec, "extend", 4):
        _keys(extension, ("group", "name", "add_mib"))
        group = _account(extension["group"], "volume group name")
        name = _account(extension["name"], "volume name")
        add = _number(extension["add_mib"], 32, 20000, "extension size")
        lines.append(f"lvextend -q -L +{add}M /dev/{group}/{name}")
    lines += [f"vgchange -q -an {name}" for name in inactive]
    return lines


def _strings(spec, key, pattern, limit, what):
    return [_match(pattern, value, what) for value in _list(spec, key, limit)]


def probe(spec) -> dict:
    """Validate what grading wants to look at. It names things; it cannot say what to run."""
    if not isinstance(spec, dict) or not set(spec) <= {
        "users",
        "groups",
        "paths",
        "access",
        "sandbox",
        "mounts",
        "storage",
        "texts",
        "archives",
        "passwords",
        "sudo",
        "umasks",
        "defaults",
        "queries",
        "scripts",
    }:
        _bad("unknown probe section")
    clean = {
        "users": [_account(u, "user name") for u in _list(spec, "users")],
        "groups": [_account(g, "group name") for g in _list(spec, "groups")],
        "paths": _strings(spec, "paths", SEEN, 16, "path"),
        "mounts": _strings(spec, "mounts", PATH, 4, "mount point"),
        "texts": _strings(spec, "texts", SEEN, 12, "path"),
        "sudo": [_account(u, "user name") for u in _list(spec, "sudo", 6)],
        "umasks": [_account(u, "user name") for u in _list(spec, "umasks", 6)],
        "defaults": bool(spec.get("defaults")),
        "scripts": [_script(i) for i in _list(spec, "scripts", 10)],
        "queries": [_query(i) for i in _list(spec, "queries", 16)],
        "passwords": [
            {
                "user": _account(_keys(i, ("user", "password"))["user"], "user name"),
                "password": _match(SECRET, i["password"], "password"),
            }
            for i in _list(spec, "passwords", 6)
        ],
        "archives": _strings(spec, "archives", PATH, 6, "path"),
        "access": [],
        "sandbox": [],
        "storage": bool(spec.get("storage")),
    }
    for item in _list(spec, "access", 30):
        _keys(item, ("user", "path", "op"), ("without",))
        if item["op"] not in ("r", "w", "x"):
            _bad("access operation")
        entry = {
            "user": _account(item["user"], "user name"),
            "path": _match(PATH, item["path"], "path"),
            "op": item["op"],
        }
        if item.get("without"):
            entry["without"] = _account(item["without"], "group name")
        clean["access"].append(entry)
    for item in _list(spec, "sandbox", 2):
        _keys(item, ("dir", "first", "second"))
        clean["sandbox"].append(
            {
                "dir": _match(PATH, item["dir"], "path"),
                "first": _account(item["first"], "user name"),
                "second": _account(item["second"], "user name"),
            }
        )
    return clean


COLLECTOR = (Path(__file__).parent / "collector.py").read_text()


def collector_payload(spec) -> str:
    """The collector with its probe, ready to send down the guest channel."""
    encoded = base64.b64encode(json.dumps(probe(spec)).encode()).decode()
    source = COLLECTOR.replace("__PROBE__", encoded)
    return base64.b64encode(gzip.compress(source.encode(), mtime=0)).decode()


# Serial and virtio consoles default to a monochrome terminal type.
PROFILE = """case "$(tty 2>/dev/null)" in /dev/ttyS0|/dev/hvc*) export TERM=xterm-256color ;; esac
"""


def cloud_init_files(spec: dict, disks: list[str]) -> list[dict]:
    def entry(path, content, mode="0644"):
        return {"path": path, "permissions": mode, "content": content}

    return [
        entry("/usr/local/lib/rhcsa-lab/agent.sh", AGENT, "0755"),
        entry("/usr/local/lib/rhcsa-lab/setup.sh", setup_script(spec, disks), "0700"),
        entry("/usr/local/lib/rhcsa-lab/boot.sh", BOOT, "0700"),
        entry("/etc/systemd/system/rhcsa-lab-agent.service", UNIT),
        entry("/etc/profile.d/rhcsa-terminal.sh", PROFILE),
    ]
