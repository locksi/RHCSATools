"""Read-only fact collector that runs INSIDE a lab machine, as root.

labd sends this source to the guest agent together with a validated probe (what to
look at). It is never imported by the application. It changes nothing the learner
can see: behavioural tests run on a copy inside a private mount namespace.

Everything it reports comes from a machine the learner controls. It is evidence,
not proof.
"""

import base64
import grp
import hashlib
import json
import os
import pwd
import stat
import subprocess
import sys
import time

PROBE = json.loads(base64.b64decode("__PROBE__"))
MAX_HASHED = 65536


def run(argv, timeout=20):
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None


def name_of(lookup, ident):
    try:
        return lookup(ident)[0]
    except KeyError:
        return str(ident)


def user(name):
    try:
        entry = pwd.getpwnam(name)
    except KeyError:
        return {"exists": False}
    groups = [name_of(grp.getgrgid, g) for g in os.getgrouplist(name, entry.pw_gid)]
    return {
        "exists": True,
        "uid": entry.pw_uid,
        "primary": name_of(grp.getgrgid, entry.pw_gid),
        "groups": sorted(set(groups)),
        "home": entry.pw_dir,
        "shell": entry.pw_shell,
        "comment": entry.pw_gecos[:100],
        **ageing(name),
    }


def shadow(name):
    try:
        with open("/etc/shadow") as handle:
            for line in handle:
                fields = line.rstrip("\n").split(":")
                if fields[0] == name and len(fields) >= 8:
                    return fields
    except OSError:
        pass
    return None


def ageing(name):
    """Numbers and a word about the password. The hash itself stays here."""
    fields = shadow(name)
    if fields is None:
        return {}
    secret = fields[1]
    state = (
        "locked"
        if secret.startswith("!") and len(secret) > 2
        else "empty"
        if secret == ""
        else "none"
        if secret.startswith(("!", "*"))
        else "set"
    )

    def number(v):
        return int(v) if v.isdigit() else -1

    return {
        "password": state,
        "changed": number(fields[2]),
        "min_days": number(fields[3]),
        "max_days": number(fields[4]),
        "warn_days": number(fields[5]),
        "inactive": number(fields[6]),
        "expires": number(fields[7]),
    }


def password_matches(item):
    fields = shadow(item["user"])
    if fields is None or not fields[1].lstrip("!").startswith("$"):
        return False
    try:
        import crypt
    except ImportError:
        return None
    secret = fields[1].lstrip("!")
    return crypt.crypt(item["password"], secret) == secret


def sudo_rules(name):
    done = run(["sudo", "-n", "-l", "-U", name])
    if done is None or done.returncode:
        return None
    rules = []
    listing = False
    for line in done.stdout.splitlines():
        if line.startswith("User ") and "may run" in line:
            listing = True
        elif listing and line.strip():
            rules.append(line.strip()[:200])
    return rules[:20]


def umask_of(name):
    done = run(["runuser", "-l", name, "-s", "/bin/bash", "-c", "umask"])
    return None if done is None or done.returncode else done.stdout.split()[-1][:5]


def defaults():
    found = {}
    try:
        with open("/etc/login.defs") as handle:
            for line in handle:
                parts = line.split()
                if len(parts) == 2 and parts[0] in ("PASS_MAX_DAYS", "PASS_MIN_DAYS", "PASS_WARN_AGE", "UMASK"):
                    found[parts[0]] = parts[1]
    except OSError:
        return None
    return found


def group(name):
    try:
        grp.getgrnam(name)
    except KeyError:
        return {"exists": False}
    return {"exists": True}


def acls(path):
    done = run(["getfacl", "-cpE", "--", path])
    if done is None or done.returncode:
        return None, None, ""
    lines = [line.strip() for line in done.stdout.splitlines() if line.strip()]
    base = ("user::", "group::", "other::")
    access = [x for x in lines if not x.startswith(("default:", *base))]
    default = [x for x in lines if x.startswith("default:")]
    # With an ACL the mode's group bits are the mask, so the owning group's own entry is needed too.
    group_obj = next((x[7:10] for x in lines if x.startswith("group::")), "")
    return access[:20], default[:20], group_obj


def path(target):
    try:
        info = os.lstat(target)
    except OSError:
        return {"exists": False}
    kind = (
        "dir"
        if stat.S_ISDIR(info.st_mode)
        else "file"
        if stat.S_ISREG(info.st_mode)
        else "symlink"
        if stat.S_ISLNK(info.st_mode)
        else "other"
    )
    found = {
        "exists": True,
        "type": kind,
        "owner": name_of(pwd.getpwuid, info.st_uid),
        "group": name_of(grp.getgrgid, info.st_gid),
        "mode": stat.S_IMODE(info.st_mode),
        "inode": info.st_ino,
        "nlink": info.st_nlink,
    }
    if kind == "symlink":
        found["target"] = os.readlink(target)[:250]
    if kind in ("dir", "file"):
        access, default, group_obj = acls(target)
        if access is not None:
            found["acl"], found["default_acl"], found["group_obj"] = access, default, group_obj
    if kind == "file" and info.st_size <= MAX_HASHED:
        with open(target, "rb") as handle:
            found["sha256"] = hashlib.sha256(handle.read(MAX_HASHED)).hexdigest()
    return found


def text(target):
    """The start of a regular file. A symbolic link is not followed."""
    try:
        handle = os.open(target, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return {"exists": False}
    with os.fdopen(handle, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            return {"exists": False}
        data = stream.read(4001)
    return {
        "exists": True,
        "whole": len(data) <= 4000,
        "lines": [line[:200] for line in data[:4000].decode(errors="replace").split("\n")[:60]],
    }


def archive(target):
    """What a tar archive holds, and how it is compressed, from its first bytes."""
    try:
        with open(target, "rb") as handle:
            head = handle.read(6)
    except OSError:
        return {"exists": False}
    kind = (
        "gzip"
        if head[:2] == b"\x1f\x8b"
        else "bzip2"
        if head[:3] == b"BZh"
        else "xz"
        if head == b"\xfd7zXZ\x00"
        else "none"
    )
    done = run(["tar", "-tf", target])
    ok = done is not None and done.returncode == 0
    members = [line[:200] for line in done.stdout.splitlines()[:60]] if ok else []
    return {"exists": True, "ok": ok, "compression": kind, "members": members}


def parents(target):
    """Every directory the kernel passes through to reach the path, outermost first."""
    found = []
    current = os.path.dirname(target)
    while current and len(found) < 8:
        entry = path(current)
        if entry["exists"]:
            found.insert(0, dict(entry, path=current))
        if current == "/":
            break
        current = os.path.dirname(current)
    return found


def access_key(item):
    return " ".join((item["user"], item["op"], item["path"], item.get("without", "")))


def access(item):
    """Can this user do this, as the kernel sees it? Optionally with one group taken away."""
    try:
        entry = pwd.getpwnam(item["user"])
    except KeyError:
        return None
    groups = os.getgrouplist(entry.pw_name, entry.pw_gid)
    primary = entry.pw_gid
    if item.get("without"):
        try:
            removed = grp.getgrnam(item["without"]).gr_gid
        except KeyError:
            return None
        groups = [g for g in groups if g != removed]
        if primary == removed:
            primary = 65534
    done = run(
        [
            "setpriv",
            f"--reuid={entry.pw_uid}",
            f"--regid={primary}",
            "--groups=" + ",".join(str(g) for g in groups or [primary]),
            "test",
            "-" + item["op"],
            item["path"],
        ]
    )
    return None if done is None or done.returncode > 1 else done.returncode == 0


# $1 is the directory, $2 and $3 are members. Runs in its own mount namespace: the copy
# covers the original only there, and disappears with the namespace.
DROPBOX = r"""
set -u
work=$(mktemp -d /run/rhcsa-probe.XXXXXX) || exit 2
mount -t tmpfs -o size=16m,mode=0755 tmpfs "$work" || exit 2
cp -a -- "$1" "$work/copy" || exit 2
mount --bind "$work/copy" "$1" || exit 2
cd / || exit 2
first="$1/.probe-first"; second="$1/.probe-second"
runuser -u "$2" -- touch "$first" 2>/dev/null && echo created=1 && echo "group=$(stat -c %G "$first")"
runuser -u "$3" -- touch "$second" 2>/dev/null && echo second=1
runuser -u "$3" -- test -w "$first" && echo editable=1
if [ -e "$first" ]; then
  runuser -u "$3" -- rm -f "$first" 2>/dev/null; [ -e "$first" ] || echo deleted=1
  if [ -e "$first" ]; then
    runuser -u "$3" -- mv "$first" "$first.moved" 2>/dev/null; [ -e "$first" ] || echo renamed=1
  fi
fi
echo done=1
"""


def dropbox(item):
    directory = item["dir"]
    if not os.path.isdir(directory) or os.path.islink(directory):
        return {"ran": False, "why": "not a directory"}
    size, count = 0, 0
    for root, dirs, files in os.walk(directory):
        for name in dirs + files:
            count += 1
            size += os.lstat(os.path.join(root, name)).st_size
        if count > 200 or size > 4 * 1024 * 1024:
            return {"ran": False, "why": "the directory is too large to copy"}
    done = run(
        [
            "unshare",
            "--mount",
            "--propagation",
            "private",
            "bash",
            "-c",
            DROPBOX,
            "probe",
            directory,
            item["first"],
            item["second"],
        ],
        timeout=40,
    )
    run(["bash", "-c", "rmdir /run/rhcsa-probe.?????? 2>/dev/null"])
    if done is None or "done=1" not in done.stdout:
        return {"ran": False, "why": "the test copy could not be made"}
    seen = dict(line.split("=", 1) for line in done.stdout.split() if "=" in line)
    return {
        "ran": True,
        "created": "created" in seen,
        "group": seen.get("group", ""),
        "second_created": "second" in seen,
        "other_deleted": "deleted" in seen,
        "other_renamed": "renamed" in seen,
        "other_writable": "editable" in seen,
    }


def tool_json(argv):
    done = run(argv)
    if done is None or done.returncode:
        return None
    try:
        return json.loads(done.stdout)
    except ValueError:
        return None


def report(tool, fields):
    data = tool_json([tool, "--reportformat", "json", "--units", "b", "--nosuffix", "-o", fields])
    try:
        return next(iter(data["report"][0].values()))[:40]
    except (TypeError, KeyError, IndexError, StopIteration):
        return None


def number(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def swaps():
    try:
        with open("/proc/swaps") as handle:
            rows = [line.split() for line in handle.readlines()[1:21]]
    except OSError:
        return None
    return [{"dev": os.path.realpath(r[0]), "size": number(r[2]) * 1024} for r in rows if len(r) > 2]


def fstab_swaps():
    done = run(["findmnt", "--fstab", "--noheadings", "--types", "swap", "-o", "SOURCE"])
    if done is None or done.returncode > 1:
        return None
    found = []
    for source in done.stdout.split()[:20]:
        if source.startswith(("UUID=", "LABEL=")):
            resolved = run(["findfs", source])
            source = resolved.stdout.strip() if resolved and not resolved.returncode else source
        found.append({"dev": os.path.realpath(source) if source.startswith("/") else source})
    return found


def resolve(source):
    """The kernel device behind an fstab source, where there is one."""
    if source.startswith(("UUID=", "LABEL=")):
        found = run(["findfs", source])
        source = found.stdout.strip() if found and not found.returncode else source
    return os.path.realpath(source) if source.startswith("/dev/") else source


def table(*selector):
    """Mounted (or configured) file systems that sit on block devices."""
    done = tool_json(["findmnt", "--json", "--list", "--bytes", *selector, "-o", "TARGET,SOURCE,FSTYPE,OPTIONS"])
    if done is None:
        return None
    rows = []
    for entry in done.get("filesystems", [])[:60]:
        source, target = entry.get("source") or "", entry.get("target") or ""
        device = resolve(source.split("[")[0])
        if not device.startswith("/dev/") and not source.startswith(("/dev/", "UUID=", "LABEL=")):
            continue
        row = {
            "dev": device,
            "source": source[:200],
            "target": target[:200],
            "fstype": entry.get("fstype") or "",
            "options": (entry.get("options") or "")[:200],
            "size": 0,
            "used": 0,
        }
        if not selector and os.path.isdir(target):
            info = os.statvfs(target)
            row["size"] = info.f_blocks * info.f_frsize
            row["used"] = (info.f_blocks - info.f_bfree) * info.f_frsize
        rows.append(row)
    return rows


def storage():
    lvs = report("lvs", "vg_name,lv_name,lv_size,lv_uuid,lv_dm_path")
    vgs = report("vgs", "vg_name,vg_extent_size,vg_free,vg_uuid")
    pvs = report("pvs", "pv_name,vg_name")
    tree = tool_json(["lsblk", "--json", "--list", "--bytes", "-o", "NAME,TYPE,SIZE,SERIAL,FSTYPE,PTTYPE,PKNAME"])
    return {
        "swaps": swaps(),
        "fstab_swaps": fstab_swaps(),
        "mounts": table(),
        "fstab": table("--fstab"),
        "lvs": None
        if lvs is None
        else [
            {
                "vg": r["vg_name"],
                "lv": r["lv_name"],
                "size": number(r["lv_size"]),
                "uuid": r["lv_uuid"],
                "dm": os.path.realpath(r["lv_dm_path"]),
            }
            for r in lvs
        ],
        "vgs": None
        if vgs is None
        else [
            {
                "vg": r["vg_name"],
                "extent": number(r["vg_extent_size"]),
                "free": number(r["vg_free"]),
                "uuid": r["vg_uuid"],
            }
            for r in vgs
        ],
        "pvs": None
        if pvs is None
        else [{"pv": os.path.basename(os.path.realpath(r["pv_name"])), "vg": r["vg_name"]} for r in pvs],
        "disks": None
        if tree is None
        else [
            {
                "name": d.get("name") or "",
                "type": d.get("type") or "",
                "size": number(d.get("size")),
                "serial": d.get("serial") or "",
                "fstype": d.get("fstype") or "",
                "pttype": d.get("pttype") or "",
                "parent": d.get("pkname") or "",
            }
            for d in tree.get("blockdevices", [])[:60]
        ],
    }


def mount(point):
    found = {"mounted": False, "fstab": False}
    now = tool_json(["findmnt", "--json", "--bytes", "-o", "SOURCE,FSTYPE,OPTIONS,UUID", "--mountpoint", point])
    if now:
        entry = now["filesystems"][-1]
        source = entry.get("source") or ""
        sizes = os.statvfs(point)
        found.update(
            mounted=True,
            source=source,
            device=os.path.realpath(source.split("[")[0]),
            fstype=entry.get("fstype") or "",
            options=(entry.get("options") or "")[:200],
            uuid=entry.get("uuid") or "",
            size=sizes.f_blocks * sizes.f_frsize,
        )
    listed = run(["findmnt", "--fstab", "--noheadings", "-o", "SOURCE,OPTIONS", "--mountpoint", point])
    lines = listed.stdout.strip().splitlines() if listed and listed.returncode == 0 else []
    found["fstab"] = bool(lines)
    fields = lines[-1].split() if lines else []
    found["fstab_source"] = fields[0][:200] if fields else ""
    found["fstab_options"] = fields[1][:200] if len(fields) > 1 else ""
    return found


def boot_id():
    with open("/proc/sys/kernel/random/boot_id") as handle:
        return handle.read().strip()


def script_key(item):
    return json.dumps([item["path"], *item["args"]])


def script_run(item):
    """The learner's script, run as nobody with an empty environment and a time limit."""
    path = item["path"]
    try:
        found = os.stat(path)
    except OSError:
        return {"exists": False}
    if not stat.S_ISREG(found.st_mode):
        return {"exists": False}
    result = {"exists": True, "executable": bool(found.st_mode & 0o111)}
    if result["executable"]:
        done = run(["timeout", "5", "runuser", "-u", "nobody", "--", "env", "-i", "PATH=/usr/bin:/bin",
                    "LANG=C", path, *item["args"]])
        if done is not None:
            result["rc"], result["out"] = done.returncode, done.stdout[:2000]
    return result


def output(argv, limit=2000):
    done = run(argv)
    return None if done is None else done.stdout.strip()[:limit]


def query(kind, arg):
    """One of a fixed set of read-only questions. The answer is text or a list of lines."""
    if kind == "unit":
        found = output(["systemctl", "show", arg, "-p", "LoadState,ActiveState,UnitFileState"])
        return None if found is None else sorted(found.splitlines())
    if kind == "deps":
        found = output(["systemctl", "show", arg, "-p", "Wants,Requires,After"])
        return None if found is None else sorted(found.splitlines())
    if kind == "exec":
        found = output(["systemctl", "show", arg, "-p", "ExecStart,Restart,Environment,Description"])
        return None if found is None else sorted(line[:400] for line in found.splitlines())
    if kind == "target":
        return output(["systemctl", "get-default"])
    if kind == "tuned":
        found = output(["tuned-adm", "active"])
        return None if found is None else found.rsplit(": ", 1)[-1]
    if kind == "tuned-recommend":
        return output(["tuned-adm", "recommend"])
    if kind == "proc":
        found = output(["ps", "-eo", "ni=,args="], 200_000) or ""
        return [" ".join(line.split()[:1]) for line in found.splitlines() if line.split()[1:2] == [arg]]
    if kind == "journal-disk":
        try:
            return "yes" if any(f for _, _, files in os.walk("/var/log/journal") for f in files) else "no"
        except OSError:
            return None
    if kind == "journal-conf":
        found = output(["systemd-analyze", "cat-config", "systemd/journald.conf"], 20_000) or ""
        values = [line.split("=", 1)[1] for line in found.splitlines() if line.startswith(arg + "=")]
        return values[-1] if values else ""
    if kind == "kargs":
        found = output(["grubby", "--info=DEFAULT"], 8_000)
        if found is None:
            return None
        args = [line for line in found.splitlines() if line.startswith("args=")]
        return args[0][6:-1].split() if args else []
    if kind == "syslog":
        marker = "rhcsa-probe-" + os.urandom(6).hex()
        run(["logger", "-p", arg + ".info", marker])
        time.sleep(3)
        hits = []
        for name in sorted(os.listdir("/var/log")):
            path = os.path.join("/var/log", name)
            try:
                if os.path.isfile(path) and not name.startswith("journal"):
                    with open(path, "rb") as handle:
                        handle.seek(max(0, os.path.getsize(path) - 65536))
                        if marker.encode() in handle.read():
                            hits.append(path)
            except OSError:
                continue
        return hits
    return None


def collect():
    facts = {
        "v": 1,
        "boot_id": boot_id(),
        "users": {n: user(n) for n in PROBE.get("users", [])},
        "groups": {n: group(n) for n in PROBE.get("groups", [])},
        "paths": {p: path(p) for p in PROBE.get("paths", [])},
        "parents": {p: parents(p) for p in PROBE.get("paths", [])},
        "access": {access_key(i): access(i) for i in PROBE.get("access", [])},
        "sandbox": {i["dir"]: dropbox(i) for i in PROBE.get("sandbox", [])},
        "sudo": {n: sudo_rules(n) for n in PROBE.get("sudo", [])},
        "umasks": {n: umask_of(n) for n in PROBE.get("umasks", [])},
        "passwords": {i["user"]: password_matches(i) for i in PROBE.get("passwords", [])},
        "scripts": {script_key(i): script_run(i) for i in PROBE.get("scripts", [])},
        "queries": {" ".join(q).strip(): query(*q) for q in PROBE.get("queries", [])},
        "defaults": defaults() if PROBE.get("defaults") else None,
        "texts": {p: text(p) for p in PROBE.get("texts", [])},
        "archives": {p: archive(p) for p in PROBE.get("archives", [])},
        "mounts": {m: mount(m) for m in PROBE.get("mounts", [])},
    }
    if PROBE.get("storage"):
        facts["storage"] = storage()
    return facts


if __name__ == "__main__":
    os.sync()  # what the learner wrote must survive the reboot that may follow
    json.dump(collect(), sys.stdout)
