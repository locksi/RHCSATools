"""The Milestone 1E scenarios on real guests: untouched, a wrong or half-done state, then solved."""
import pytest

from apps.exercises.families import FAMILIES

from .test_grading_real import guest, reference  # noqa: F401 (pytest fixture)

pytestmark = [pytest.mark.django_db, pytest.mark.virtualization]

# What the exercise names, read back from its definition.


def _paths(g):
    return [d["path"] for d in g.exercise.setup.get("dirs", [])], [f["path"] for f in g.exercise.setup.get("files", [])]


def _mount(g, index=0):
    return g.exercise.setup["volumes"]["volumes"][index]


def _device(volume):
    return f"/dev/{volume['group']}/{volume['name']}"


def script(g):
    _, (path,) = _paths(g)
    g.run(*reference(g), f"chmod 0755 {path}")
    g.fails("runnable by everyone", "mode:", "access:")
    g.run(f"chmod u=rwx,g=rx,o= {path}")


def handover(g):
    (directory,), _ = _paths(g)
    top = reference(g)[0].replace(" -R", "")
    g.run(top)
    g.fails("top directory only", "owner:")
    g.run(*reference(g))


def publish(g):
    (directory,), files = _paths(g)
    g.run(reference(g)[0], f"chmod 0770 {directory}", f"chmod 0660 {' '.join(files)}")
    g.fails("members can change", "access:")
    g.run(*reference(g))


def acl_exception(g):
    (directory,), (path,) = _paths(g)
    g.run(f"chmod o+x {directory}", f"chmod o+r {path}")
    g.fails("opened to other", "no-other")
    g.run(f"chmod o= {directory} {path}", *reference(g))


def listing(g):
    (directory,), _ = _paths(g)
    g.run(*reference(g), f"chmod 0750 {directory}")
    g.fails("partner can list", "access:")
    g.run(f"chmod 0710 {directory}")


def shared_edit(g):
    first, second, third = reference(g)
    g.run(first, second)
    g.fails("no default ACL", "dropbox:edit")
    g.run(third)


def acl_mask(g):
    _, (path,) = _paths(g)
    reader = g.users()[1]
    g.run(f"setfacl -m u:{reader}:rw,m::rw {path}")
    g.fails("write granted", "access:")
    g.run(f"setfacl -m u:{reader}:r,m::r {path}")


def wrong_owner(g):
    (directory,), (path,) = _paths(g)
    g.run(f"chmod 0777 {directory}", f"chmod 0666 {path}")
    g.fails("opened instead of repaired", "mode:", "access:")
    g.run(f"chmod 0750 {directory}", f"chmod 0640 {path}", *reference(g))


def exposed(g):
    g.run(reference(g)[0])
    g.fails("one finding of three", "mode:", "access:")
    g.run(*reference(g)[1:])


def by_extents(g):
    commands = reference(g)
    count = int(commands[0].split()[-2])
    name = commands[0].split()[3]
    group = commands[0].split()[-1]
    g.run(f"lvcreate -y -n {name} -L {count}M {group}")
    g.fails("megabytes instead of extents", "lv-extents", kind="check")
    g.run(f"lvremove -y {group}/{name}", *commands)


def mount_existing(g):
    volume = _mount(g)
    g.run(f"mkdir -p {volume['mount']}", f"mount {_device(volume)} {volume['mount']}")
    temporary = g.fails("mounted by hand", "fstab", "persisted")
    assert temporary.persistence == "temporary"
    g.run(*reference(g))


def swap(g):
    commands = reference(g)
    g.run(*commands[:3])
    temporary = g.fails("swapon only", "swap-fstab", "swap-persisted")
    assert temporary.persistence == "temporary"
    g.run(*commands[3:], "swapon -a")


def migrate(g):
    commands = reference(g)
    g.run(*commands[:3])
    g.fails("old disk still in the group", "group-disk", "disk-released", kind="check")
    g.run(*commands[3:])


def retire(g):
    umount, edit, reload, remove, extend = reference(g)
    g.run(umount, remove)
    g.fails("stale fstab line", "unused:", kind="check")
    g.run(edit, reload, extend)


def partition_extend(g):
    commands = reference(g)
    g.run(*commands[:3], commands[3].replace(" -r", ""))
    g.fails("file system not grown", "fs-size", kind="check")
    g.run(f"resize2fs {commands[3].split()[-1]}")


def bad_fstab(g):
    volume = _mount(g)
    mount = volume["mount"]
    g.run(f"sed -i '\\# {mount} #d' /etc/fstab", "systemctl daemon-reload", f"mount {_device(volume)} {mount}")
    temporary = g.fails("line deleted and mounted by hand", "persisted")
    assert temporary.persistence == "temporary"
    g.run(f"echo '{_device(volume)} {mount} {volume['fs']} defaults 0 0' >> /etc/fstab", "systemctl daemon-reload",
          "mount -a")


def lost_mount(g):
    volume = _mount(g)
    commands = reference(g)
    g.run(*commands[:2], f"mount {_device(volume)} {volume['mount']}")
    temporary = g.fails("mounted by hand", "fstab", "persisted")
    assert temporary.persistence == "temporary"
    g.run(f"vgchange -ay {volume['group']}", *commands[2:])


def swapped(g):
    first, second = _mount(g, 0), _mount(g, 1)
    # the definition mounts each volume on the other's directory
    g.run(f"umount {first['mount']} {second['mount']}", f"mount {_device(first)} {second['mount']}",
          f"mount {_device(second)} {first['mount']}")
    temporary = g.fails("corrected by hand only", "persisted:")
    assert temporary.persistence == "temporary"
    g.run(*reference(g))


def read_only(g):
    volume = _mount(g)
    g.run(f"mount -o remount,rw {volume['mount']}")
    temporary = g.fails("remounted only", "persisted")
    assert temporary.persistence == "temporary"
    g.run(*reference(g))


def partition_swap(g):
    commands = reference(g)
    g.run(*commands[:4], commands[6])
    temporary = g.fails("swapon only", "swap-fstab", "swap-persisted")
    assert temporary.persistence == "temporary"
    g.run(*commands[4:6], "swapon -a")


def swap_lost(g):
    commands = reference(g)
    g.run(commands[0])
    temporary = g.fails("swapon only", "swap-fstab", "swap-persisted")
    assert temporary.persistence == "temporary"
    g.run(*commands[1:], "swapon -a")


STEPS = {f.__name__.replace("_", "-"): f for f in (
    script, handover, publish, acl_exception, listing, shared_edit, acl_mask, wrong_owner, exposed, by_extents,
    mount_existing, swap, migrate, retire, partition_extend, bad_fstab, lost_mount, swapped, read_only,
    partition_swap, swap_lost)}
EVERY = [(family, level, name) for family, module in FAMILIES.items()
         for level, names in module.SCENARIOS.items() for name in names if name in STEPS]


@pytest.mark.parametrize("family,level,scenario", EVERY, ids=[e[2] for e in EVERY])
def test_new_scenario(guest, family, level, scenario):  # noqa: F811
    g = guest(family, level, scenario)
    g.untouched()
    STEPS[scenario](g)
    g.passes("reference")
