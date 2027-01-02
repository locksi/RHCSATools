"""Real guests driven directly through QEMU, for sweeping many scenarios.

The same base image, first-boot seed, setup script, guest agent and fact collector as labd, but
without libvirt, and with a memory snapshot, so a scenario starts from a booted machine in seconds.
What this does not exercise is the path through labd and libvirt; other tests here do that.

Machines of one lab share a private layer 2 segment made of Unix sockets. Nothing else is reachable.
"""
import base64
import contextlib
import gzip
import json
import os
import re
import shutil
import socket
import subprocess
import threading
import time
import uuid
from pathlib import Path

from labd import guest as labguest
from labd import seed

PASSWORD = "harness-only-1"
QEMU = shutil.which("qemu-system-x86_64") or shutil.which("qemu-kvm") or "/usr/libexec/qemu-kvm"
KVM = os.access("/dev/kvm", os.R_OK | os.W_OK)

SHELL = """
import json, subprocess, sys
try:
    done = subprocess.run(["bash", "-c", {script!r}], capture_output=True, text=True, timeout={seconds},
                          stdin=subprocess.DEVNULL, errors="replace")
    json.dump({{"rc": done.returncode, "out": done.stdout[-60000:], "err": done.stderr[-8000:]}}, sys.stdout)
except subprocess.TimeoutExpired:
    json.dump({{"rc": 124, "out": "", "err": "timed out"}}, sys.stdout)
"""


class GuestError(Exception):
    pass


class Hub:
    """An Ethernet hub between QEMU processes: every frame goes to every other port."""

    def __init__(self, directory: Path):
        self.path = directory / "hub"
        self.ports: set[str] = set()
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        self.sock.bind(str(self.path))
        threading.Thread(target=self._run, daemon=True).start()

    def port(self, name: str) -> str:
        path = str(self.path.parent / name)
        self.ports.add(path)
        return path

    def _run(self):
        while True:
            try:
                frame, source = self.sock.recvfrom(70000)
            except OSError:
                return
            for port in self.ports - {source}:
                with contextlib.suppress(OSError):
                    self.sock.sendto(frame, socket.MSG_DONTWAIT, port)

    def close(self):
        self.sock.close()


class Guest:
    def __init__(self, work: Path, image: Path, name="server", peers=("server",), disks=(), hub=None,
                 interfaces=1, memory=1536, vcpus=1, setup=None):
        self.name, self.disks = name, list(disks)
        self.dir = Path(work) / name
        self.dir.mkdir(parents=True)
        self.lab = str(uuid.uuid4())
        self.heard = bytearray()
        self.hub = hub or Hub(self.dir)
        system = self.dir / "root.qcow2"
        subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", "-F", "qcow2", "-b", str(image), str(system)],
                       check=True)
        files = [(system, "root")]
        for disk, size in self.disks:
            path = self.dir / f"{disk}.qcow2"
            subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", str(path), f"{size}G"], check=True)
            files.append((path, disk))
        iso = self.dir / "seed.iso"
        index = list(peers).index(name)
        seed.build_iso(iso, seed.documents(self.lab, name, name, seed.hash_password(PASSWORD), interfaces, index,
                                           list(peers), uuid.uuid4().hex[:8], setup or {},
                                           [d for d, _ in self.disks]))
        argv = [QEMU, "-machine", "q35", "-accel", "kvm" if KVM else "tcg,thread=multi", "-cpu",
                "host" if KVM else "max", "-m", str(memory), "-smp", str(vcpus), "-display", "none", "-vga", "none",
                "-smbios", "type=1,serial=ds=nocloud", "-device", "virtio-rng-pci",
                "-monitor", f"unix:{self.dir}/mon,server=on,wait=off",
                "-chardev", f"socket,id=ser,path={self.dir}/ser,server=on,wait=off", "-serial", "chardev:ser",
                "-device", "virtio-serial-pci", "-chardev", f"socket,id=ch,path={self.dir}/ch,server=on,wait=off",
                "-device", f"virtserialport,chardev=ch,name={labguest.CHANNEL}",
                "-chardev", "null,id=t1", "-device", "virtconsole,chardev=t1",
                "-chardev", "null,id=t2", "-device", "virtconsole,chardev=t2",
                "-device", "virtio-scsi-pci", "-drive", f"if=none,id=seed,format=raw,readonly=on,file={iso}",
                "-device", "scsi-cd,drive=seed"]
        for number, (path, serial) in enumerate(files):
            argv += ["-drive", f"if=none,id=d{number},format=qcow2,file={path},discard=unmap",
                     "-device", f"virtio-blk-pci,drive=d{number},serial={serial}"]
        for number in range(interfaces):
            local = self.hub.port(f"{name}-{number}")
            argv += ["-netdev", f"dgram,id=n{number},local.type=unix,local.path={local},"
                                f"remote.type=unix,remote.path={self.hub.path}",
                     "-device", f"virtio-net-pci,netdev=n{number},mac={seed.mac_address(self.lab, name, number)}"]
        self.process = subprocess.Popen(argv, stdin=subprocess.DEVNULL,
                                        stdout=(self.dir / "qemu.log").open("wb"), stderr=subprocess.STDOUT)
        self.serial, self.channel, self.monitor = (self._connect(n) for n in ("ser", "ch", "mon"))
        threading.Thread(target=self._listen, daemon=True).start()
        self._hmp("")

    def _connect(self, name):
        deadline = time.monotonic() + 30
        while True:
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                sock.connect(str(self.dir / name))
                return sock
            except OSError:
                sock.close()
                if self.process.poll() is not None or time.monotonic() > deadline:
                    raise GuestError((self.dir / "qemu.log").read_text()[-500:]) from None
                time.sleep(0.1)

    # --- serial console ------------------------------------------------------

    def _listen(self):
        with (self.dir / "serial.log").open("wb", buffering=0) as log:
            while True:
                try:
                    data = self.serial.recv(4096)
                except OSError:
                    return
                if not data:
                    return
                log.write(data)
                self.heard += data

    def forget(self):
        self.heard.clear()

    def type(self, text):
        self.serial.sendall(text.encode())

    def expect(self, pattern, seconds=300):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            found = re.search(pattern.encode(), bytes(self.heard))
            if found:
                return found
            if self.process.poll() is not None:
                raise GuestError(f"{self.name}: QEMU exited")
            time.sleep(0.2)
        raise GuestError(f"{self.name}: no {pattern!r} on the console within {seconds}s: {bytes(self.heard)[-400:]!r}")

    # --- monitor -------------------------------------------------------------

    def _hmp(self, command, seconds=180):
        if command:
            self.monitor.sendall(command.encode() + b"\n")
        self.monitor.settimeout(seconds)
        answer = b""
        while not answer.rstrip().endswith(b"(qemu)"):
            data = self.monitor.recv(4096)
            if not data:
                raise GuestError("the monitor closed")
            answer += data
        text = re.sub(rb"\x1b\[[0-9;]*[A-Za-z]", b"", answer).decode(errors="replace")
        if "Error" in text:
            raise GuestError(text[-300:])
        return text

    def save(self, name="ready"):
        self.shell("sync", 60)
        self._hmp(f"savevm {name}")

    def load(self, name="ready"):
        self._hmp(f"loadvm {name}")
        self._hmp("cont")

    # --- the guest agent -----------------------------------------------------

    def _ask(self, line, prefix, seconds):
        self.channel.settimeout(0.5)
        with contextlib.suppress(TimeoutError):
            while self.channel.recv(65536):  # whatever an earlier, abandoned request left
                pass
        self.channel.settimeout(seconds)
        self.channel.sendall(line.encode() + b"\n")
        deadline, answer = time.monotonic() + seconds, b""
        while time.monotonic() < deadline:
            try:
                data = self.channel.recv(1 << 20)
            except TimeoutError:
                break
            if not data:
                raise GuestError("the agent channel closed")
            answer += data
            for row in answer.split(b"\n")[:-1]:
                if row.startswith(prefix.encode()):
                    return row.decode()
        raise GuestError(f"{self.name}: the agent did not answer within {seconds}s")

    def python(self, source, seconds=100):
        nonce = uuid.uuid4().hex[:16]
        payload = base64.b64encode(gzip.compress(source.encode())).decode()
        row = self._ask(f"collect {nonce} {payload}", f"facts {nonce}", seconds)
        return gzip.decompress(base64.b64decode(row.split(" ", 2)[2])).decode(errors="replace")

    def shell(self, script, seconds=80):
        """Run as root. Returns (exit status, output, errors)."""
        text = self.python(SHELL.format(script=script, seconds=seconds), seconds + 20)
        if not text:
            return 125, "", "no answer"
        done = json.loads(text)
        return done["rc"], done["out"], done["err"]

    def long(self, script, seconds=600):
        """For anything that may outlast one request: run it in the background and wait."""
        mark = f"/run/harness-{uuid.uuid4().hex[:8]}"
        encoded = base64.b64encode(script.encode()).decode()
        self.shell(f"echo {encoded} | base64 -d > {mark}.sh; "
                   f"systemd-run -q --collect bash -c 'bash {mark}.sh > {mark}.out 2>&1; echo $? > {mark}.rc'")
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            time.sleep(1.5)
            _, out, _ = self.shell(f"cat {mark}.rc 2>/dev/null", 30)
            if out.strip():
                code = int(out)
                _, out, _ = self.shell(f"cat {mark}.out; rm -f {mark}.*", 60)
                return code, out, ""
        return 124, "", "timed out"

    def learner(self, commands, seconds=300, user="student", ssh=False):
        """Run a learner's commands in their own login shell, in order, stopping at the first failure.
        sudo asks for no password meanwhile; the drop-in that arranges it is removed again."""
        body = "set -eo pipefail\n" + "\n".join(commands) + "\n"
        encoded = base64.b64encode(body.encode()).decode()
        run = f'runuser -l {user} -c "bash -l $f"'
        if ssh:
            # A command started by runuser keeps the harness's SELinux domain, in which some programs (rsync)
            # are confined. A real login is unconfined, and logging in over SSH gives exactly that.
            home = f"/home/{user}/.ssh"
            run = (f"install -d -m 700 -o {user} -g {user} {home}; restorecon -R {home}; "
                   f"cp {home}/authorized_keys /root/harness.had 2>/dev/null; "
                   f"runuser -u {user} -- ssh-keygen -q -t ed25519 -N '' -f {home}/harness; "
                   f"cat {home}/harness.pub >> {home}/authorized_keys; chown {user}: {home}/authorized_keys; "
                   f"chmod 600 {home}/authorized_keys; runuser -u {user} -- ssh -q -i {home}/harness "
                   f"-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o BatchMode=yes "
                   f"{user}@localhost bash -l $f; c=$?; rm -f {home}/harness {home}/harness.pub; "
                   f"if [ -f /root/harness.had ]; then cat /root/harness.had > {home}/authorized_keys; "
                   f"rm -f /root/harness.had; else rm -f {home}/authorized_keys; fi; (exit $c)")
        return self.long(
            "echo 'Defaults:%wheel !authenticate' > /etc/sudoers.d/zz-harness; chmod 440 /etc/sudoers.d/zz-harness\n"
            f"f=$(mktemp /tmp/harness.XXXXXX); echo {encoded} | base64 -d > $f; chown {user} $f\n"
            f"cd /home/{user}; {run}; code=$?\n"
            "rm -f $f /etc/sudoers.d/zz-harness; exit $code", seconds)

    def setup(self, spec):
        """The same script labd would have put in the first boot, run now."""
        script = labguest.setup_script(spec, [d for d, _ in self.disks])
        self.long(script, 400)
        _, out, _ = self.shell("cat /var/lib/rhcsa-lab/setup")
        if out.strip() != "ok":
            line = re.search(r"step (\d+)", out)
            detail = script.splitlines()[int(line.group(1)) - 1] if line else ""
            raise GuestError(f"{self.name}: setup said {out.strip()!r}: {detail[:200]}")

    def facts(self, probe):
        payload = labguest.collector_payload(probe)
        nonce = uuid.uuid4().hex[:16]
        row = self._ask(f"collect {nonce} {payload}", f"facts {nonce}", 110)
        try:
            return json.loads(gzip.decompress(base64.b64decode(row.split(" ", 2)[2])))
        except (ValueError, IndexError) as exc:
            raise GuestError(f"{self.name}: the collector gave no answer") from exc

    # --- power ---------------------------------------------------------------

    def wait(self, seconds=600):
        """Until the login prompt and the agent are both there."""
        self.expect(r"login: ?$|login:", seconds)
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            with contextlib.suppress(GuestError):
                code, out, _ = self.shell("cat /var/lib/rhcsa-lab/setup", 20)
                if code == 0 and out.strip() in ("ok",) or out.startswith(("failed", "missing")):
                    return out.strip()
            time.sleep(1)
        raise GuestError(f"{self.name}: the agent never became ready")

    def reboot(self, seconds=600):
        """Returns "login" or "emergency"."""
        self.forget()
        with contextlib.suppress(GuestError):
            self.shell("systemd-run -q --on-active=1 systemctl reboot", 20)
        self.expect(r"login:|emergency mode|rescue mode|root password for maintenance|root account is locked", seconds)
        text = bytes(self.heard)
        if b"login:" not in text:
            return "emergency"
        self.wait(seconds)
        return "login"

    def close(self):
        for sock in (self.serial, self.channel, self.monitor):
            with contextlib.suppress(OSError):
                sock.close()
        self.process.kill()
        self.process.wait(20)
        shutil.rmtree(self.dir, ignore_errors=True)
