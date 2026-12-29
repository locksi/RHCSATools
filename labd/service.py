"""The verbs labd offers. Arguments are validated; objects are found only by instance and lab id."""
import base64
import json
import os
import re
import secrets
import shutil
import threading
import zlib
from pathlib import Path

from . import guest, seed, validate, xmlgen
from .config import Config
from .console import Hub
from .errors import LabdError
from .images import GIB, Registry, run

SYSTEM_DISK = "root"
MAX_REPLY = 200_000  # one line from the guest agent
MAX_FACTS = 400_000  # after decompression


class Service:
    def __init__(self, config: Config, host):
        self.config = config
        self.host = host
        self.state = Path(config.state_dir)
        self.images = Registry(self.state, "images")
        self.media = Registry(self.state, "media")
        self.labs = self.state / "labs"
        self._lock = threading.RLock()  # one mutating operation at a time: simple and enough for one host
        self.consoles = Hub()

    def prepare(self):
        for directory in (self.state, self.labs):
            directory.mkdir(parents=True, exist_ok=True)
            directory.chmod(0o711)  # QEMU must be able to reach the disks, not list them
        self.images.prepare()
        self.media.prepare()

    # --- lab records ---------------------------------------------------------

    def _directory(self, lab):
        return self.labs / validate.lab_id(lab)

    def _record(self, instance, lab, *, create=False):
        path = self._directory(lab) / "lab.json"
        try:
            record = json.loads(path.read_text())
        except FileNotFoundError:
            if not create:
                raise LabdError("not_found", "No such lab") from None
            path.parent.mkdir(parents=True, exist_ok=True)
            path.parent.chmod(0o711)
            record = {"instance": instance, "lab": lab, "vms": {}}
            self._save(record)
        if record["instance"] != instance:
            raise LabdError("not_found", "No such lab")
        return record

    def _save(self, record):
        path = self._directory(record["lab"]) / "lab.json"
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(record))
        temporary.chmod(0o600)
        os.replace(temporary, path)

    def _machine(self, instance, lab, vm):
        record = self._record(instance, lab)
        try:
            return record, record["vms"][validate.name(vm, "machine name")]
        except KeyError:
            raise LabdError("not_found", "No such machine in this lab") from None

    def _disk_path(self, lab, vm, disk):
        return self._directory(lab) / f"{vm}-{disk}.qcow2"

    def _info(self, lab, vm, machine):
        state = self.host.state(xmlgen.domain_name(lab, vm))
        checkpoints = self._directory(lab) / "checkpoints"
        return {
            "name": vm, "state": state, "vcpus": machine["vcpus"], "memory_mib": machine["memory_mib"],
            "disks": machine["disks"], "interfaces": machine["interfaces"], "image_id": machine["image_id"],
            "address": machine["address"],
            "checkpoints": sorted(p.name for p in checkpoints.glob("*")
                                  if (p / f"{vm}-{SYSTEM_DISK}.qcow2").exists()),
        }

    def _allocated(self):
        totals = {"vms": 0, "vcpus": 0, "memory_mib": 0, "storage_gib": 0, "labs": 0}
        for path in self.labs.glob("*/lab.json"):
            record = json.loads(path.read_text())
            totals["labs"] += 1
            for machine in record["vms"].values():
                totals["vms"] += 1
                totals["vcpus"] += machine["vcpus"]
                totals["memory_mib"] += machine["memory_mib"]
                totals["storage_gib"] += machine["system_gib"] + sum(d["size_gib"] for d in machine["disks"])
        return totals

    # --- host and images -----------------------------------------------------

    def readiness(self, instance):
        items = self.host.check()
        images = self.images.list()
        items.append({"title": "Base images", "status": "pass" if images else "fail",
                      "detail": f"{len(images)} registered" if images else
                      "None registered. Run: labd image register"})
        failed = [i for i in items if i["status"] == "fail"]
        summary = f"Not ready: {failed[0]['title']}: {failed[0]['detail']}" if failed else "Lab host ready."
        return {"ready": not failed, "summary": summary, "items": items,
                "virtualization": "kvm" if self.host.kvm() else "emulated"}

    def capacity(self, instance):
        usage = shutil.disk_usage(self.state)
        return {**self.host.info(), "storage_free_gib": usage.free // GIB,
                "storage_total_gib": usage.total // GIB, "allocated": self._allocated(),
                "limits": vars(self.config.limits), "virtualization": "kvm" if self.host.kvm() else "emulated"}

    def list_images(self, instance):
        return self.images.list()

    def validate_image(self, instance, image):
        with self._lock:
            return self.images.verify(validate.image_id(image), full=True)

    def list_labs(self, instance):
        """Every lab id with anything left on this host, for orphan cleanup."""
        found = set()
        for path in self.labs.glob("*/lab.json"):
            record = json.loads(path.read_text())
            if record["instance"] == instance:
                found.add(record["lab"])
        for group in self.host.tagged():
            found.update(tag["lab"] for _, tag in group if tag["instance"] == instance)
        return sorted(found)

    # --- provisioning --------------------------------------------------------

    def create_network(self, instance, lab):
        with self._lock:
            self._record(instance, lab, create=True)
            self.host.ensure_network(xmlgen.network_name(lab), xmlgen.network(instance, lab))

    def create_vm(self, instance, lab, vm, image, vcpus, memory_mib, disks, interfaces, password,
                  peers=None, media="", setup=None):
        limits = self.config.limits
        validate.name(vm, "machine name")
        validate.integer(vcpus, 1, limits.max_vcpus, "vCPUs")
        validate.integer(memory_mib, 512, limits.max_memory_mib_per_vm, "Memory (MiB)")
        validate.integer(interfaces, 1, 4, "Network interfaces")
        validate.password(password)
        if not isinstance(disks, list) or len(disks) > limits.max_extra_disks:
            raise LabdError("limit", "Too many virtual disks")
        wanted = []
        for disk in disks:
            if not isinstance(disk, dict) or set(disk) != {"name", "size_gib"}:
                raise LabdError("invalid", "A disk has a name and a size, nothing else")
            validate.name(disk["name"], "disk name")
            validate.integer(disk["size_gib"], 1, limits.max_disk_gib, "Disk size (GiB)")
            wanted.append({"name": disk["name"], "size_gib": disk["size_gib"]})
        if len({d["name"] for d in wanted} | {SYSTEM_DISK}) != len(wanted) + 1:
            raise LabdError("invalid", "Disk names must be unique and not 'root'")
        peers = [validate.name(p, "peer") for p in (peers or [vm])]
        guest.setup_script(setup or {}, [d["name"] for d in wanted])  # reject a bad setup before building
        image_record = self.images.verify(validate.image_id(image))
        media_path = str(self.media.path(self.media.verify(media)["id"])) if media else ""

        with self._lock:
            record = self._record(instance, lab, create=True)
            if vm in record["vms"]:
                raise LabdError("conflict", "That machine already exists")
            system_gib = image_record["virtual_size_gib"]
            self._check_capacity(vcpus, memory_mib, system_gib + sum(d["size_gib"] for d in wanted))
            index = peers.index(vm) if vm in peers else 0
            machine = {"image_id": image, "vcpus": vcpus, "memory_mib": memory_mib, "disks": wanted,
                       "interfaces": interfaces, "system_gib": system_gib, "address": seed.address(index),
                       "media": media_path}
            # Recorded before anything is created, so a failure part way can always be cleaned up.
            record["vms"][vm] = machine
            self._save(record)
            try:
                self._build(instance, lab, vm, machine, password, peers, index, setup or {})
            except Exception:
                self._destroy_machine(record, vm)
                raise
            return self._info(lab, vm, machine)

    def _check_capacity(self, vcpus, memory_mib, storage_gib):
        limits, used = self.config.limits, self._allocated()
        checks = (("machines", used["vms"] + 1, limits.max_vms),
                  ("vCPUs", used["vcpus"] + vcpus, limits.max_vcpus),
                  ("MiB of memory", used["memory_mib"] + memory_mib, limits.max_memory_mib),
                  ("GiB of storage", used["storage_gib"] + storage_gib, limits.max_storage_gib))
        for what, total, maximum in checks:
            if total > maximum:
                raise LabdError("limit", f"This needs {total} {what}; the host limit is {maximum}")
        if shutil.disk_usage(self.state).free // GIB < limits.min_free_disk_gib:
            raise LabdError("limit", "The host is low on disk space")

    def _build(self, instance, lab, vm, machine, password, peers, index, setup):
        system = self._disk_path(lab, vm, SYSTEM_DISK)
        run(["qemu-img", "create", "-q", "-f", "qcow2", "-F", "qcow2",
             "-b", str(self.images.path(machine["image_id"])), str(system)])
        disks = [(str(system), SYSTEM_DISK)]
        for disk in machine["disks"]:
            path = self._disk_path(lab, vm, disk["name"])
            run(["qemu-img", "create", "-q", "-f", "qcow2", str(path), f"{disk['size_gib']}G"])
            disks.append((str(path), disk["name"]))
        for path, _ in disks:
            os.chmod(path, 0o600)
        iso = self._directory(lab) / f"{vm}-seed.iso"
        seed.build_iso(iso, seed.documents(lab, vm, vm, seed.hash_password(password), machine["interfaces"],
                                           index, peers, os.urandom(4).hex(), setup,
                                           [d["name"] for d in machine["disks"]]))
        cdroms = [str(iso)] + ([machine["media"]] if machine["media"] else [])
        self.host.ensure_network(xmlgen.network_name(lab), xmlgen.network(instance, lab))
        self.host.define_domain(xmlgen.domain(
            instance=instance, lab=lab, vm=vm, kvm=self.host.kvm(), vcpus=machine["vcpus"],
            memory_mib=machine["memory_mib"], disks=disks, cdroms=cdroms, interfaces=machine["interfaces"]))

    # --- power ---------------------------------------------------------------

    def _power(self, instance, lab, vm, verb, allowed, target=None):
        with self._lock:
            _, machine = self._machine(instance, lab, vm)
            name = xmlgen.domain_name(lab, vm)
            state = self.host.state(name)
            if state != target:  # repeating a request is harmless
                if state not in allowed:
                    raise LabdError("conflict", f"Cannot do that while the machine is {state}")
                if verb == "reboot":
                    self.consoles.clear_lab(instance, lab)  # so the old login prompt is not mistaken for ready
                elif verb in {"create", "destroy"}:
                    self.consoles.close_lab(instance, lab)
                self.host.action(name, verb)
            return self._info(lab, vm, machine)

    def start_vm(self, instance, lab, vm):
        with self._lock:
            _, machine = self._machine(instance, lab, vm)
            self.images.verify(machine["image_id"])
            memory = self.host.info()["memory_available_mib"]
            name = xmlgen.domain_name(lab, vm)
            needed = machine["memory_mib"] + self.config.limits.reserve_memory_mib
            if self.host.state(name) == "stopped" and memory and memory < needed:
                raise LabdError("limit", f"Not enough free memory on the host: {memory} MiB free, {needed} needed")
            return self._power(instance, lab, vm, "create", {"stopped"}, "running")

    def shutdown_vm(self, instance, lab, vm):
        """Ask the guest to power off. The caller polls, and may then force it."""
        return self._power(instance, lab, vm, "shutdown", {"running"}, "stopped")

    def force_off_vm(self, instance, lab, vm):
        return self._power(instance, lab, vm, "destroy", {"running", "paused"}, "stopped")

    def restart_vm(self, instance, lab, vm):
        return self._power(instance, lab, vm, "reboot", {"running"})

    def pause_vm(self, instance, lab, vm):
        return self._power(instance, lab, vm, "suspend", {"running"}, "paused")

    def resume_vm(self, instance, lab, vm):
        return self._power(instance, lab, vm, "resume", {"paused"}, "running")

    def inspect_vm(self, instance, lab, vm):
        try:
            _, machine = self._machine(instance, lab, vm)
        except LabdError as exc:
            if exc.code != "not_found":
                raise
            return {"name": validate.name(vm), "state": "missing"}
        return self._info(lab, vm, machine)

    def boot_ready(self, instance, lab, vm):
        _, machine = self._machine(instance, lab, vm)
        watched = self.consoles.get((instance, lab, vm, "serial"))
        if watched is not None and not watched.closed:  # someone is watching it boot: do not take it over
            ready = b"login:" in bytes(watched.backlog)
        else:
            ready = self.host.console_probe(xmlgen.domain_name(lab, vm))
        if ready:
            self.images.mark_boot_verified(machine["image_id"])
        return ready

    # --- terminals -----------------------------------------------------------

    def console(self, instance, lab, vm, port):
        """The shared session for one console; the server relays bytes to and from it."""
        self._machine(instance, lab, vm)
        if port not in guest.PORTS:
            raise LabdError("invalid", "Unknown terminal")
        name = xmlgen.domain_name(lab, vm)
        if self.host.state(name) not in {"running", "paused"}:
            raise LabdError("conflict", "The machine is not running")
        device = None if port == "serial" else f"ua-{port}"
        return self.consoles.open((instance, lab, vm, port), lambda: self.host.open_console(name, device))

    def console_resize(self, instance, lab, vm, port, rows, cols):
        self._machine(instance, lab, vm)
        if port not in guest.PORTS:
            raise LabdError("invalid", "Unknown terminal")
        validate.integer(rows, 5, 300, "Rows")
        validate.integer(cols, 20, 500, "Columns")
        reply = self.host.channel_request(xmlgen.domain_name(lab, vm), guest.CHANNEL,
                                          f"resize {guest.PORTS[port]} {rows} {cols}", expect_reply=True)
        if reply != "ok":
            raise LabdError("conflict", "The machine did not accept the window size yet")

    def setup_status(self, instance, lab, vm):
        """How far the guest got with its starting state: ok, running, pending, failed or missing."""
        self._machine(instance, lab, vm)
        reply = self.host.channel_request(xmlgen.domain_name(lab, vm), guest.CHANNEL, "status",
                                          expect_reply=True)
        words = reply.split()
        if len(words) < 2 or words[0] != "status" or words[1] not in {"ok", "running", "failed", "missing"}:
            return {"state": "pending", "detail": ""}
        # The guest is not trusted: keep only a short, plain description.
        detail = re.sub(r"[^A-Za-z0-9 ._-]", "", " ".join(words[2:]))[:80]
        return {"state": words[1], "detail": detail}

    def collect_facts(self, instance, lab, vm, probe):
        """Run the read-only collector in the guest. The answer is untrusted data."""
        self._machine(instance, lab, vm)
        nonce = secrets.token_hex(8)
        reply = self.host.channel_request(
            xmlgen.domain_name(lab, vm), guest.CHANNEL, f"collect {nonce} {guest.collector_payload(probe)}",
            expect_reply=True, seconds=100, prefix=f"facts {nonce} ", limit=MAX_REPLY)
        if not reply:
            raise LabdError("conflict", "The guest agent did not answer")
        try:
            packed = base64.b64decode(reply.split(" ", 2)[2], validate=True)
            unpacker = zlib.decompressobj(16 + zlib.MAX_WBITS)
            data = unpacker.decompress(packed, MAX_FACTS)
            if unpacker.unconsumed_tail or not unpacker.eof:
                raise ValueError("too large or cut off")
            facts = json.loads(data)
        except (ValueError, IndexError, zlib.error, RecursionError):
            raise LabdError("conflict", "The guest agent's answer was not usable") from None
        if not isinstance(facts, dict):
            raise LabdError("conflict", "The guest agent's answer was not usable")
        return facts

    def boot_state(self, instance, lab, vm):
        """What the serial console shows of the current boot. Keeps listening between calls."""
        self._machine(instance, lab, vm)
        name = xmlgen.domain_name(lab, vm)
        if self.host.state(name) != "running":
            return "off"
        session = self.consoles.open((instance, lab, vm, "serial"),
                                     lambda: self.host.open_console(name, None))
        return session.boot_state()

    # --- devices -------------------------------------------------------------

    def attach_disk(self, instance, lab, vm, name, size_gib):
        limits = self.config.limits
        validate.name(name, "disk name")
        validate.integer(size_gib, 1, limits.max_disk_gib, "Disk size (GiB)")
        with self._lock:
            record, machine = self._machine(instance, lab, vm)
            if name == SYSTEM_DISK or any(d["name"] == name for d in machine["disks"]):
                raise LabdError("conflict", "A disk with that name is already attached")
            if len(machine["disks"]) >= limits.max_extra_disks:
                raise LabdError("limit", "Too many virtual disks")
            if self._allocated()["storage_gib"] + size_gib > limits.max_storage_gib:
                raise LabdError("limit", "That would exceed the host storage limit")
            path = self._disk_path(lab, vm, name)
            run(["qemu-img", "create", "-q", "-f", "qcow2", str(path), f"{size_gib}G"])
            path.chmod(0o600)
            try:
                self.host.attach(xmlgen.domain_name(lab, vm),
                                 xmlgen.extra_disk(str(path), name, len(machine["disks"]) + 1))
            except Exception:
                path.unlink(missing_ok=True)
                raise
            machine["disks"].append({"name": name, "size_gib": size_gib})
            self._save(record)
            return self._info(lab, vm, machine)

    def attach_interface(self, instance, lab, vm):
        """Add another NIC on the same isolated lab network. There is no other network to choose."""
        import xml.etree.ElementTree as ET
        with self._lock:
            record, machine = self._machine(instance, lab, vm)
            if machine["interfaces"] >= 4:
                raise LabdError("limit", "Too many network interfaces")
            element = xmlgen.interface(lab, vm, machine["interfaces"])
            self.host.attach(xmlgen.domain_name(lab, vm), ET.tostring(element, encoding="unicode"))
            machine["interfaces"] += 1
            self._save(record)
            return self._info(lab, vm, machine)

    # --- checkpoints ---------------------------------------------------------

    def _files(self, lab, vm, machine):
        return [self._disk_path(lab, vm, d) for d in [SYSTEM_DISK, *[d["name"] for d in machine["disks"]]]]

    def _require_stopped(self, lab, vm):
        if self.host.state(xmlgen.domain_name(lab, vm)) != "stopped":
            raise LabdError("conflict", "Power the machine off first")

    def create_checkpoint(self, instance, lab, vm, name):
        """Copy every disk of a powered-off machine. The new set replaces the old one only when complete."""
        validate.name(name, "checkpoint name")
        with self._lock:
            _, machine = self._machine(instance, lab, vm)
            self._require_stopped(lab, vm)
            files = self._files(lab, vm, machine)
            needed = sum(f.stat().st_size for f in files)
            if shutil.disk_usage(self.state).free - needed < self.config.limits.min_free_disk_gib * GIB:
                raise LabdError("limit", "Not enough disk space for a checkpoint")
            final = self._directory(lab) / "checkpoints" / name
            final.mkdir(parents=True, exist_ok=True)
            staged = []
            try:
                for source in files:
                    staged.append(final / (source.name + ".new"))
                    shutil.copyfile(source, staged[-1])
                    staged[-1].chmod(0o600)
            except OSError as exc:
                for path in staged:
                    path.unlink(missing_ok=True)
                raise LabdError("failed", f"Could not save the checkpoint: {exc.strerror}") from None
            for path in staged:
                os.replace(path, path.with_suffix(""))
            return self._info(lab, vm, machine)

    def restore_checkpoint(self, instance, lab, vm, name):
        validate.name(name, "checkpoint name")
        with self._lock:
            _, machine = self._machine(instance, lab, vm)
            self._require_stopped(lab, vm)
            saved = self._directory(lab) / "checkpoints" / name
            files = self._files(lab, vm, machine)
            if not all((saved / f.name).is_file() for f in files):
                raise LabdError("not_found", "No complete checkpoint with that name")
            staged = []
            try:
                for target in files:  # copy everything first: a full disk must not leave half a restore
                    staged.append(target.with_suffix(".restore"))
                    shutil.copyfile(saved / target.name, staged[-1])
                    staged[-1].chmod(0o600)
            except OSError as exc:
                for path in staged:
                    path.unlink(missing_ok=True)
                raise LabdError("failed", f"Could not restore: {exc.strerror}") from None
            for path, target in zip(staged, files, strict=True):
                os.replace(path, target)
            return self._info(lab, vm, machine)

    # --- destruction ---------------------------------------------------------

    def _destroy_machine(self, record, vm):
        lab = record["lab"]
        self.consoles.close_lab(record["instance"], lab)
        self.host.remove_domain(xmlgen.domain_name(lab, vm))
        directory = self._directory(lab)
        for path in [*directory.glob(f"{vm}-*"), *directory.glob(f"checkpoints/*/{vm}-*")]:
            path.unlink(missing_ok=True)
        record["vms"].pop(vm, None)
        self._save(record)

    def destroy_vm(self, instance, lab, vm):
        validate.name(vm, "machine name")
        with self._lock:
            try:
                record = self._record(instance, lab)
            except LabdError as exc:
                if exc.code == "not_found":
                    return
                raise
            if vm in record["vms"]:
                self._destroy_machine(record, vm)

    def destroy_lab(self, instance, lab):
        """Remove everything belonging to one lab of this instance, even if the record was lost."""
        directory = self._directory(lab)
        with self._lock:
            path = directory / "lab.json"
            if path.exists() and json.loads(path.read_text())["instance"] != instance:
                return  # another instance's lab: not ours to touch
            self.consoles.close_lab(instance, lab)
            domains, networks = self.host.tagged()
            for name, tag in domains:
                if tag["instance"] == instance and tag["lab"] == lab:
                    self.host.remove_domain(name)
            for name, tag in networks:
                if tag["instance"] == instance and tag["lab"] == lab:
                    self.host.remove_network(name)
            if directory.exists():
                shutil.rmtree(directory)


#: verb -> required and optional arguments. Anything else is rejected.
VERBS = {
    "readiness": ((), ()), "capacity": ((), ()), "list_images": ((), ()), "list_labs": ((), ()),
    "validate_image": (("image",), ()), "create_network": (("lab",), ()), "destroy_lab": (("lab",), ()),
    "create_vm": (("lab", "vm", "image", "vcpus", "memory_mib", "disks", "interfaces", "password"),
                  ("peers", "media", "setup")),
    **{verb: (("lab", "vm"), ()) for verb in (
        "start_vm", "shutdown_vm", "force_off_vm", "restart_vm", "pause_vm", "resume_vm", "inspect_vm",
        "boot_ready", "boot_state", "attach_interface", "destroy_vm")},
    "collect_facts": (("lab", "vm", "probe"), ()),
    "attach_disk": (("lab", "vm", "name", "size_gib"), ()),
    "setup_status": (("lab", "vm"), ()), "console": (("lab", "vm", "port"), ()),
    "console_resize": (("lab", "vm", "port", "rows", "cols"), ()),
    "create_checkpoint": (("lab", "vm", "name"), ()), "restore_checkpoint": (("lab", "vm", "name"), ()),
}


def dispatch(service: Service, verb, instance, args):
    if verb not in VERBS:
        raise LabdError("invalid", "Unknown verb")
    required, optional = VERBS[verb]
    if not isinstance(args, dict) or set(required) - set(args) or set(args) - set(required) - set(optional):
        raise LabdError("invalid", f"Wrong arguments for {verb}")
    validate.name(instance, "instance")
    return getattr(service, verb)(instance, **args)
