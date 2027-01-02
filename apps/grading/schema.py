"""Guest evidence is untrusted input. Keep what has the expected shape; drop the rest.

Dropping is deliberate: a requirement that then finds nothing to judge reports an
error, which never counts against the learner.
"""
TEXT = 300


def _text(value):
    return isinstance(value, str) and len(value) <= TEXT


def _int(value):
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value < 2 ** 63


def _bool(value):
    return isinstance(value, bool)


def _output(value):
    return isinstance(value, str) and len(value) <= 2000


def _signed(value):
    return isinstance(value, int) and not isinstance(value, bool) and -2 <= value < 2 ** 31


def _texts(value):
    return isinstance(value, list) and len(value) <= 60 and all(_text(v) for v in value)


def _shape(value, required, optional=()):
    if not isinstance(value, dict) or not all(k in value and check(value[k]) for k, check in required.items()):
        return False
    return all(check(value[k]) for k, check in optional if k in value)


def _user(v):
    if not _shape(v, {"exists": _bool}):
        return False
    numbers = ("changed", "min_days", "max_days", "warn_days", "inactive", "expires")
    return not v["exists"] or _shape(v, {"groups": _texts, "primary": _text}, (
        ("uid", _int), ("home", _text), ("shell", _text), ("comment", _text), ("password", _text),
        *((n, _signed) for n in numbers)))


def _path(v):
    if not _shape(v, {"exists": _bool}):
        return False
    if not v["exists"]:
        return True
    optional = (("sha256", _text), ("group_obj", _text), ("target", _text), ("inode", _int), ("nlink", _int))
    if not _shape(v, {"type": _text, "owner": _text, "group": _text, "mode": _int}, optional):
        return False
    return v["type"] not in ("dir", "file") or _shape(v, {"acl": _texts, "default_acl": _texts})


def _mount(v):
    if not _shape(v, {"mounted": _bool, "fstab": _bool}, (("fstab_source", _text), ("fstab_options", _text))):
        return False
    return not v["mounted"] or _shape(v, {"source": _text, "device": _text, "fstype": _text, "options": _text,
                                          "uuid": _text, "size": _int})


def _sandbox(v):
    if not _shape(v, {"ran": _bool}):
        return False
    if not v["ran"]:
        return _text(v.get("why"))
    return _shape(v, {"created": _bool, "group": _text, "second_created": _bool, "other_deleted": _bool,
                      "other_renamed": _bool}, (("other_writable", _bool),))


def _file_text(v):
    if not _shape(v, {"exists": _bool}):
        return False
    return not v["exists"] or _shape(v, {"whole": _bool, "lines": _texts})


def _archive(v):
    if not _shape(v, {"exists": _bool}):
        return False
    return not v["exists"] or _shape(v, {"ok": _bool, "compression": _text, "members": _texts})


def _rows(required):
    def check(value):
        return isinstance(value, list) and len(value) <= 60 and all(_shape(r, required) for r in value)

    return check


_MOUNT_ROW = {"dev": _text, "source": _text, "target": _text, "fstype": _text, "options": _text, "size": _int,
              "used": _int}


def _parents(v):
    return isinstance(v, list) and len(v) <= 8 and all(_path(e) and _text(e.get("path")) for e in v)


_STORAGE = {
    "mounts": _rows(_MOUNT_ROW),
    "fstab": _rows(_MOUNT_ROW),
    "swaps": _rows({"dev": _text, "size": _int}),
    "fstab_swaps": _rows({"dev": _text}),
    "lvs": _rows({"vg": _text, "lv": _text, "size": _int, "uuid": _text, "dm": _text}),
    "vgs": _rows({"vg": _text, "extent": _int, "free": _int, "uuid": _text}),
    "pvs": _rows({"pv": _text, "vg": _text}),
    "disks": _rows({"name": _text, "type": _text, "size": _int, "serial": _text, "fstype": _text, "pttype": _text,
                    "parent": _text}),
}
_SECTIONS = {
    "users": _user, "groups": lambda v: _shape(v, {"exists": _bool}), "paths": _path, "mounts": _mount,
    "access": lambda v: v is None or _bool(v), "sandbox": _sandbox, "parents": _parents,
    "texts": _file_text, "archives": _archive,
    "scripts": lambda v: _shape(v, {"exists": _bool}, (("executable", _bool), ("rc", _int), ("out", _output))),
    "queries": lambda v: v is None or _text(v) or _texts(v),
    "sudo": lambda v: v is None or _texts(v), "umasks": lambda v: v is None or _text(v),
    "passwords": lambda v: v is None or _bool(v),
}


def clean(facts) -> dict:
    """Raises ValueError when the answer is not a fact report at all."""
    if not isinstance(facts, dict) or facts.get("v") != 1 or not _text(facts.get("boot_id")):
        raise ValueError("not a fact report")
    result = {"v": 1, "boot_id": facts["boot_id"]}
    for section, check in _SECTIONS.items():
        values = facts.get(section)
        result[section] = {k: v for k, v in values.items() if _text(k) and check(v)} if isinstance(
            values, dict) else {}
    found = facts.get("defaults")
    result["defaults"] = {k: v for k, v in found.items() if _text(k) and _text(v)} if isinstance(found, dict) else None
    storage = facts.get("storage")
    storage = storage if isinstance(storage, dict) else {}
    result["storage"] = {k: storage[k] if check(storage.get(k)) else None for k, check in _STORAGE.items()}
    return result
