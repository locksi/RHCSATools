"""Tables of what was observed on a machine: identity, services, network, security and the rest.

Only what the exercise's own probe collected is shown, so an empty table is not a claim about the machine."""

# title -> query kinds shown under it
GROUPS = (
    ("Services, boot and processes", ("unit", "unitfile", "unit-state", "enabled", "active", "target",
                                      "default-target", "process", "nice", "tuned", "cmdline", "journal", "timer")),
    ("Scheduled work and time", ("crontab", "cron-d", "atq", "chrony", "timezone")),
    ("Network", ("addresses", "routes", "nmcli", "hostname", "hosts")),
    ("SELinux and firewall", ("selinux", "context", "fcontext", "boolean", "ports", "default-zone", "zone")),
    ("File systems", ("fstab", "mounts", "filesystems", "swaps", "automount")),
    ("Packages", ("rpm", "repos", "flatpak", "flatpak-remotes")),
    ("Remote access and logins", ("sshd", "ssh-login", "ssh-alias", "login-env")),
)


def _kind(key):
    kind = key.split(" ", 1)[0]
    return "flatpak" if kind.startswith("flatpak") else kind


def _text(value):
    if isinstance(value, list):
        return "; ".join(value) or "nothing"
    return "not there" if value is None or value == "" else str(value)


def sections(facts) -> list:
    found = []
    users = [(name, f"uid {u.get('uid', '?')} · primary {u.get('primary', '?')} · also in "
              f"{', '.join(g for g in u.get('groups', []) if g != u.get('primary')) or 'no other group'} · "
              f"{u.get('shell', '?')} · password {u.get('password') or 'unknown'}" if u.get("exists")
              else "no such account") for name, u in sorted((facts.get("users") or {}).items())]
    groups = [(name, "exists" if g.get("exists") else "no such group")
              for name, g in sorted((facts.get("groups") or {}).items())]
    found += [("Accounts", users), ("Groups", groups)]
    queries = facts.get("queries") or {}
    known = {k for _, kinds in GROUPS for k in kinds}
    for title, kinds in (*GROUPS, ("Other observations", None)):
        rows = [(key, _text(value)) for key, value in sorted(queries.items())
                if (_kind(key) in kinds if kinds else _kind(key) not in known)]
        found.append((title, rows))
    return [{"title": title, "rows": [{"name": n, "value": v[:600]} for n, v in rows]} for title, rows in found if rows]


def changes(before, after) -> list:
    old, new = ({(s["title"], r["name"]): r["value"] for s in sections(f) for r in s["rows"]} for f in (before, after))
    return [{"what": f"{title}: {name}", "change": "added" if key not in old else
             "removed" if key not in new else "changed",
             "details": f"{old.get(key, 'nothing')} → {new.get(key, 'nothing')}"}
            for key in sorted(set(old) | set(new)) for title, name in (key,) if old.get(key) != new.get(key)]
