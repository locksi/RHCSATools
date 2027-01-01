"""Discretionary access as Linux decides it, for explanation and what-if questions.

This predicts from owner, group, mode bits and POSIX ACLs only. It knows nothing of
SELinux, mount options, attributes or capabilities; the guest's own answer, where one
was collected, is what counts.
"""
NAMES = {"r": "read", "w": "write", "x": "execute or search"}
BITS = {"r": 4, "w": 2, "x": 1}


def symbolic(mode: int, kind: str = "file") -> str:
    """The ten characters ls -l shows."""
    out = "d" if kind == "dir" else "-"
    for shift, special, letter in ((6, 0o4000, "s"), (3, 0o2000, "s"), (0, 0o1000, "t")):
        triple = (mode >> shift) & 7
        out += ("r" if triple & 4 else "-") + ("w" if triple & 2 else "-")
        run = bool(triple & 1)
        if mode & special:
            out += letter if run else letter.upper()
        else:
            out += "x" if run else "-"
    return out


def _perm(text: str) -> int:
    return sum(BITS[c] for c in text if c in BITS)


def _text(bits: int) -> str:
    return "".join(c if bits & v else "-" for c, v in BITS.items())


def parse_acl(entries) -> tuple[dict, dict, int | None]:
    users, groups, mask = {}, {}, None
    for entry in entries or []:
        parts = entry.split(":")
        if len(parts) != 3:
            continue
        tag, name, perms = parts
        if tag == "user" and name:
            users[name] = _perm(perms)
        elif tag == "group" and name:
            groups[name] = _perm(perms)
        elif tag == "mask":
            mask = _perm(perms)
    return users, groups, mask


def rights(user: str, groups: set, obj: dict) -> tuple[int, str, str]:
    """(bits that apply, which class, why). Exactly one class is used: the first that matches."""
    mode = obj["mode"]
    named_users, named_groups, mask = parse_acl(obj.get("acl"))
    if user == obj["owner"]:
        return (mode >> 6) & 7, "owner", f"{user} owns it, so only the owner bits are considered"
    if user in named_users:
        limit = 7 if mask is None else mask
        got = named_users[user] & limit
        note = f"ACL entry user:{user}:{_text(named_users[user])}, limited by the mask {_text(limit)}"
        return got, "named user", note
    matching = []
    if obj["group"] in groups:
        group_obj = obj.get("group_obj")
        own = _perm(group_obj) if mask is not None and group_obj else (mode >> 3) & 7
        matching.append((obj["group"], own))
    matching += [(name, bits) for name, bits in named_groups.items() if name in groups]
    if matching:
        limit = 7 if mask is None else mask
        got = 0
        for _, bits in matching:
            got |= bits & limit
        names = ", ".join(name for name, _ in matching)
        note = f"{user} is in {names}" + (f"; the ACL mask {_text(limit)} limits it" if mask is not None else "")
        return got, "group", note
    return mode & 7, "other", f"{user} is neither the owner nor in the group, so 'other' applies"


def _step(user, groups, obj, needed):
    if user == "root":
        ok = needed != "x" or obj["type"] == "dir" or bool(obj["mode"] & 0o111)
        return {"path": obj["path"], "needed": NAMES[needed], "class": "root", "bits": "rwx", "ok": ok,
                "why": "root bypasses these checks" + ("" if ok else ", but nobody has execute on this file")}
    bits, cls, why = rights(user, groups, obj)
    return {"path": obj["path"], "needed": NAMES[needed], "class": cls, "bits": _text(bits),
            "ok": bool(bits & BITS[needed]), "why": why}


def evaluate(user: str, groups, chain: list[dict], op: str) -> dict:
    """`chain` is every directory from the top down, then the object. `op`: r, w, x or delete."""
    groups = set(groups)
    *above, target = chain
    steps = []
    for directory in above if op != "delete" else above[:-1]:
        steps.append(_step(user, groups, directory, "x"))
        if not steps[-1]["ok"]:
            return {"allowed": False, "steps": steps,
                    "reason": f"No search permission on {directory['path']}: nothing below it is reached."}
    if op != "delete":
        steps.append(_step(user, groups, target, op))
        ok = steps[-1]["ok"]
        return {"allowed": ok, "steps": steps,
                "reason": f"The {steps[-1]['class']} class applies to {target['path']} and "
                          f"{'includes' if ok else 'does not include'} {NAMES[op]}."}
    parent = above[-1]
    for needed in ("x", "w"):
        steps.append(_step(user, groups, parent, needed))
        if not steps[-1]["ok"]:
            return {"allowed": False, "steps": steps,
                    "reason": f"Deleting changes the directory: {parent['path']} needs write and search."}
    if parent["mode"] & 0o1000 and user not in ("root", parent["owner"], target["owner"]):
        return {"allowed": False, "steps": steps,
                "reason": f"The sticky bit on {parent['path']} lets only the file's owner, the directory's "
                          "owner or root remove it."}
    return {"allowed": True, "steps": steps,
            "reason": f"{parent['path']} gives write and search. The file's own mode does not matter."}


def matrix(obj: dict) -> dict:
    mode, kind = obj["mode"], obj["type"]
    rows = [{"label": label, "who": who, "bits": [bool((mode >> shift) & v) for v in (4, 2, 1)],
             "text": _text((mode >> shift) & 7), "octal": (mode >> shift) & 7}
            for label, who, shift in (("Owner", obj["owner"], 6), ("Group", obj["group"], 3), ("Others", "", 0))]
    special = []
    if mode & 0o4000:
        special.append("SetUID: " + ("an executed file runs with its owner's identity" if kind == "file"
                                     else "no effect on a directory"))
    if mode & 0o2000:
        special.append("SetGID: " + ("new entries take the directory's group" if kind == "dir"
                                     else "an executed file runs with its group"))
    if mode & 0o1000:
        special.append("Sticky: in this directory only owners may delete or rename" if kind == "dir"
                       else "Sticky: no effect on a file")
    users, groups, mask = parse_acl(obj.get("acl"))
    return {"rows": rows, "symbolic": symbolic(mode, kind), "octal": f"{mode:04o}", "special": special,
            "acl": list(obj.get("acl") or []), "mask": None if mask is None else _text(mask),
            "meaning": ("r lists the names, w creates, removes and renames entries, x lets you pass through"
                        if kind == "dir" else "r reads the contents, w changes them, x runs it as a program")}
