"""Turns storage facts into a drawing of the layers. Pure: the template only places shapes.

Nothing is invented. A value the machine did not give is shown as unknown.
"""
GIB = 1024 ** 3
MIB = 1024 ** 2
COLUMN, WIDTH, HEIGHT, GAP = 196, 172, 74, 14
BAR = WIDTH - 16
COLUMNS = ("Disks and partitions", "Physical volumes", "Volume groups", "Logical volumes",
           "File systems, mounts and fstab")

KNOWLEDGE = {
    "disk": ("A block device the kernel sees.", "Holds a partition table, or is used whole.",
             "lsblk, lsblk -o NAME,SIZE,SERIAL,FSTYPE, parted DEVICE print", "lsblk(8), parted(8)",
             "Writing to the wrong disk. Check size and serial first."),
    "part": ("A region of a disk described by the partition table.", "Behaves like a smaller disk.",
             "parted DEVICE print, udevadm settle", "parted(8), sfdisk(8)",
             "Confusing GB with GiB; forgetting to wait for the device node."),
    "pv": ("A disk or partition labelled for LVM.", "Gives its space to one volume group as extents.",
           "pvs, pvcreate, pvmove, pvremove", "pvcreate(8), pvmove(8)",
           "Removing a PV that still holds extents."),
    "vg": ("A pool made of physical volumes.", "Hands out fixed-size extents to logical volumes.",
           "vgs, vgcreate -s, vgextend, vgreduce, vgchange -ay", "vgcreate(8), vgextend(8)",
           "Forgetting that the extent size is fixed at creation."),
    "lv": ("A block device built from extents of one group.", "Holds a file system or swap.",
           "lvs, lvcreate, lvextend -r, lvremove", "lvcreate(8), lvextend(8)",
           "Extending the volume and not the file system on it."),
    "fs": ("Structures on a block device that hold files.", "Records its own size and is attached at a mount point.",
           "df -h, findmnt, blkid, mkfs, xfs_growfs, resize2fs, mount", "mkfs.xfs(8), xfs_growfs(8), resize2fs(8)",
           "Recreating a file system to fix a mount problem: that destroys the data."),
    "swap": ("Space the kernel may page memory to.", "Enabled with swapon, at boot from /etc/fstab.",
             "swapon --show, mkswap, swapon, free -h", "mkswap(8), swapon(8)",
             "Enabling it by hand only."),
}


def size(value):
    if value is None:
        return "unknown"
    return f"{value / GIB:.2f} GiB" if value >= GIB else f"{value / MIB:.0f} MiB"


def _node(ident, kind, column, title, lines, depends=(), props=(), status="", fill=None, gap=0.0):
    what, does, commands, docs, mistakes = KNOWLEDGE[kind]
    return {"id": ident, "kind": kind, "column": column, "title": title, "lines": list(lines), "status": status,
            "fill": None if fill is None else round(BAR * max(0.0, min(1.0, fill))),
            "gap": round(BAR * max(0.0, min(1.0, gap))), "depends": list(depends), "props": list(props),
            "what": what, "does": does, "commands": commands, "docs": docs, "mistakes": mistakes}


def _place(nodes):
    """Stack each column, trying to keep a node level with what it is built from."""
    placed, bottom = {}, [0] * len(COLUMNS)
    for node in sorted(nodes, key=lambda n: n["column"]):
        column = node["column"]
        wanted = min((placed[d]["y"] for d in node["depends"] if d in placed), default=0)
        node["x"], node["y"] = column * COLUMN, max(bottom[column], wanted)
        bottom[column] = node["y"] + HEIGHT + GAP
        placed[node["id"]] = node
    edges = []
    for node in nodes:
        for other in node["depends"]:
            if other in placed:
                source = placed[other]
                edges.append({"x1": source["x"] + WIDTH, "y1": source["y"] + HEIGHT // 2,
                              "x2": node["x"], "y2": node["y"] + HEIGHT // 2})
    return {"nodes": nodes, "edges": edges, "columns": [(i * COLUMN, name) for i, name in enumerate(COLUMNS)],
            "width": len(COLUMNS) * COLUMN - (COLUMN - WIDTH), "height": max([*bottom, HEIGHT])}


def _mapper(volume):
    return f"{volume['vg'].replace('-', '--')}-{volume['lv'].replace('-', '--')}"


def lvm(storage: dict) -> dict | None:
    """From observed facts. None when the machine did not answer about its storage."""
    disks, pvs, vgs, lvs = (storage.get(k) for k in ("disks", "pvs", "vgs", "lvs"))
    if disks is None or pvs is None or vgs is None or lvs is None:
        return None
    mounts, fstab = storage.get("mounts"), storage.get("fstab")
    swaps = {s["dev"] for s in storage.get("swaps") or []}
    swap_listed = {s["dev"] for s in storage.get("fstab_swaps") or []}
    held = {p["pv"] for p in pvs}
    by_name = {d["name"]: d for d in disks}
    # Lab disks, and anything LVM uses. The guest's own system disk is left out.
    shown = [d for d in disks if d["type"] == "disk" and (d["serial"].startswith("disk") or d["name"] in held)]
    biggest = max([d["size"] for d in shown] + [1])
    nodes = []

    def block(device, column, depends):
        """A partition or whole disk that carries something other than LVM."""
        kind = "PV" if device["name"] in held else None
        if kind:
            return
        if device["fstype"] == "swap" or f"/dev/{device['name']}" in swaps:
            active = f"/dev/{device['name']}" in swaps
            nodes.append(_node(f"swap:{device['name']}", "swap", 4, f"Swap on {device['name']}",
                               ["active" if active else "not active",
                                "in fstab" if f"/dev/{device['name']}" in swap_listed else "not in fstab"],
                               depends, status="ok" if active else "warn"))

    for disk in shown:
        parts = [d for d in disks if d["type"] == "part" and d["parent"] == disk["name"]]
        use = sum(p["size"] for p in parts) / disk["size"] if parts else (1.0 if disk["name"] in held else 0.0)
        nodes.append(_node(f"disk:{disk['name']}", "disk", 0, f"/dev/{disk['name']}",
                           [size(disk["size"]), f"{disk['pttype']} table" if disk["pttype"] else
                            ("used whole" if disk["name"] in held else "empty")],
                           fill=use, props=[("Size", size(disk["size"])), ("Serial", disk["serial"] or "none"),
                                            ("Partition table", disk["pttype"] or "none")]))
        for part in parts:
            nodes.append(_node(f"part:{part['name']}", "part", 0, f"/dev/{part['name']}",
                               [size(part["size"]), "partition"], [f"disk:{disk['name']}"],
                               fill=part["size"] / disk["size"], props=[("Size", size(part["size"]))]))
            block(part, 0, [f"part:{part['name']}"])
        if not parts:
            block(disk, 0, [f"disk:{disk['name']}"])
    for pv in pvs:
        device = by_name.get(pv["pv"])
        depends = [] if device is None else [f"{'part' if device['type'] == 'part' else 'disk'}:{pv['pv']}"]
        capacity = device["size"] if device else None
        nodes.append(_node(f"pv:{pv['pv']}", "pv", 1, f"PV {pv['pv']}",
                           [size(capacity), f"in {pv['vg']}" if pv["vg"] else "in no group"], depends,
                           fill=(capacity or 0) / biggest,
                           props=[("Device", f"/dev/{pv['pv']}"), ("Size", size(capacity)),
                                  ("Volume group", pv["vg"] or "none")]))
    for vg in vgs:
        members = [p["pv"] for p in pvs if p["vg"] == vg["vg"]]
        allocated = sum(v["size"] for v in lvs if v["vg"] == vg["vg"])
        total = allocated + vg["free"]
        nodes.append(_node(f"vg:{vg['vg']}", "vg", 2, f"VG {vg['vg']}",
                           [f"{size(total)} total", f"{size(vg['free'])} free"], [f"pv:{m}" for m in members],
                           fill=allocated / total if total else 0,
                           props=[("Total", size(total)), ("Allocated", size(allocated)), ("Free", size(vg["free"])),
                                  ("Extent size", size(vg["extent"])),
                                  ("Free extents", str(vg["free"] // vg["extent"]) if vg["extent"] else "unknown")]))
    extent = {v["vg"]: v["extent"] for v in vgs}
    for volume in lvs:
        ident = f"lv:{volume['vg']}/{volume['lv']}"
        entry = by_name.get(_mapper(volume))
        fstype = entry["fstype"] if entry else ""
        mounted = next((m for m in mounts or [] if m["dev"] == volume["dm"]), None)
        listed = [f for f in fstab or [] if f["dev"] == volume["dm"]]
        count = volume["size"] // extent[volume["vg"]] if extent.get(volume["vg"]) else None
        nodes.append(_node(ident, "lv", 3, f"LV {volume['lv']}",
                           [size(volume["size"]), f"{count} extents" if count is not None else "extents unknown"],
                           [f"vg:{volume['vg']}"], fill=volume["size"] / biggest,
                           props=[("Device", f"/dev/{volume['vg']}/{volume['lv']}"), ("Size", size(volume["size"])),
                                  ("Extents", str(count) if count is not None else "unknown")]))
        active = volume["dm"] in swaps
        if fstype == "swap" or active:
            nodes.append(_node(f"swap:{volume['vg']}/{volume['lv']}", "swap", 4, "Swap",
                               ["active" if active else "not active",
                                "in fstab" if volume["dm"] in swap_listed else "not in fstab"], [ident],
                               status="ok" if active and volume["dm"] in swap_listed else "warn",
                               props=[("Active", "yes" if active else "no"),
                                      ("Persistent", "yes" if volume["dm"] in swap_listed else "no")]))
            continue
        if not fstype and not mounted and not listed:
            continue
        total = mounted["size"] if mounted and mounted["size"] else None
        short = total is not None and total < volume["size"] * 0.9
        where = mounted["target"] if mounted else (listed[0]["target"] if listed else "")
        persistent = "unknown" if fstab is None else ("yes" if listed else "no")
        status, note = "ok", f"mounted on {where}"
        if short:
            status, note = "bad", "smaller than its volume"
        elif mounts is None:
            status, note = "plain", "mount state unknown"
        elif not mounted:
            status, note = "warn", "not mounted"
        elif persistent != "yes":
            status, note = "warn", "not in fstab"
        props = [("Type", fstype or (mounted or {}).get("fstype") or "unknown"),
                 ("Capacity", size(total)), ("Used", size(mounted["used"]) if mounted else "unknown"),
                 ("Mounted", f"on {mounted['target']} ({mounted['options']})" if mounted else
                  ("unknown" if mounts is None else "no")),
                 ("In /etc/fstab", f"{listed[0]['target']} {listed[0]['options']} as {listed[0]['source']}"
                  if listed else persistent),
                 ("Volume size", size(volume["size"]))]
        nodes.append(_node(f"fs:{volume['vg']}/{volume['lv']}", "fs", 4,
                           f"{fstype or 'file system'} {where}".strip(),
                           [f"{size(total)} of {size(volume['size'])}" if total is not None else "size unknown",
                            note], [ident], props, status,
                           fill=(total / volume["size"]) if total is not None else 0,
                           gap=1 - total / volume["size"] if short else 0))
    drawing = _place(nodes)
    drawing["warnings"] = [
        f"{n['title']}: the file system is smaller than its logical volume ({n['lines'][0]})."
        for n in nodes if n["kind"] == "fs" and n["gap"]]
    return drawing


def conceptual(diagram: dict) -> dict:
    """The starting layout as the exercise defines it. Not read from any machine."""
    nodes = []
    for disk in diagram.get("disks", []):
        nodes.append(_node(f"disk:{disk['name']}", "disk", 0, f"{disk['size_gib']} GiB disk", [disk["name"]],
                           props=[("Size", f"{disk['size_gib']} GiB")]))
    for group in diagram.get("groups", []):
        for name in group["disks"]:
            nodes.append(_node(f"pv:{name}", "pv", 1, f"PV on {name}", [f"in {group['name']}"], [f"disk:{name}"]))
        nodes.append(_node(f"vg:{group['name']}", "vg", 2, f"VG {group['name']}", [""],
                           [f"pv:{n}" for n in group["disks"]]))
    for volume in diagram.get("volumes", []):
        ident = f"lv:{volume['group']}/{volume['name']}"
        shown = f"{volume['size_gib']} GiB" if volume.get("size_gib") else "size not stated"
        nodes.append(_node(ident, "lv", 3, f"LV {volume['name']}", [shown], [f"vg:{volume['group']}"]))
        nodes.append(_node(f"fs:{volume['group']}/{volume['name']}", "fs", 4, f"{volume['fs']} {volume['mount']}",
                           ["as prepared"], [ident]))
    return {**_place(nodes), "warnings": []}


def changes(before: dict, after: dict) -> list[dict]:
    """What differs between two drawings, node by node."""
    old, new = ({n["id"]: n for n in d["nodes"]} for d in (before, after))
    found = []
    for ident in sorted(old.keys() | new.keys()):
        a, b = old.get(ident), new.get(ident)
        if a is None:
            found.append({"what": b["title"], "change": "added", "details": ", ".join(b["lines"])})
        elif b is None:
            found.append({"what": a["title"], "change": "removed", "details": ", ".join(a["lines"])})
        else:
            was, now = dict(a["props"]), dict(b["props"])
            differing = [f"{k}: {was.get(k, '-')} → {now.get(k, '-')}" for k in sorted(was.keys() | now.keys())
                         if was.get(k) != now.get(k) and k != "Used"]
            if differing:
                found.append({"what": b["title"], "change": "changed", "details": "; ".join(differing)})
    return found
