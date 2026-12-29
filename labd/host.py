"""Thin wrapper over the libvirt API. The service's only door to the hypervisor."""
import contextlib
import os
import shutil
import threading
import time

from . import xmlgen
from .errors import LabdError

try:
    import libvirt
except ImportError:  # pragma: no cover - reported through readiness
    libvirt = None

STATES = {1: "running", 2: "running", 3: "paused", 4: "running", 5: "stopped", 6: "stopped", 7: "paused"}


_event_loop_lock = threading.Lock()
_event_loop_started = False


def _start_event_loop():
    """Non-blocking console streams only receive data while libvirt's event loop runs.

    Must be called before the connection that uses the stream is opened.
    """
    global _event_loop_started
    with _event_loop_lock:
        if _event_loop_started:
            return
        libvirt.virEventRegisterDefaultImpl()
        # Keeps the loop waking up so that it can never block with nothing to wait for.
        libvirt.virEventAddTimeout(500, lambda *args: None, None)

        def run():
            while True:
                libvirt.virEventRunDefaultImpl()

        threading.Thread(target=run, name="libvirt-events", daemon=True).start()
        _event_loop_started = True


class LibvirtHost:
    def __init__(self, uri: str, allow_emulation: bool = False):
        self.uri = uri
        self.allow_emulation = allow_emulation
        self._channel_locks: dict = {}  # per machine: a long collection must not stall other labs
        if libvirt is not None:
            libvirt.registerErrorHandler(lambda *args: None, None)  # errors are raised, not printed
            _start_event_loop()

    @contextlib.contextmanager
    def _conn(self):
        if libvirt is None:
            raise LabdError("unavailable", "The libvirt Python bindings (python3-libvirt) are not installed")
        try:
            conn = libvirt.open(self.uri)
        except libvirt.libvirtError as exc:
            raise LabdError("unavailable", f"Cannot connect to libvirt: {exc.get_error_message()}") from None
        try:
            yield conn
        except libvirt.libvirtError as exc:
            raise LabdError("failed", f"libvirt: {exc.get_error_message()}"[:300]) from None
        finally:
            conn.close()

    @staticmethod
    def _find(lookup, name):
        try:
            return lookup(name)
        except libvirt.libvirtError as exc:
            if exc.get_error_code() in {libvirt.VIR_ERR_NO_DOMAIN, libvirt.VIR_ERR_NO_NETWORK}:
                return None
            raise

    def _domain(self, conn, name):
        domain = self._find(conn.lookupByName, name)
        if domain is None:
            raise LabdError("not_found", "The machine does not exist")
        return domain

    def kvm(self) -> bool:
        return os.access("/dev/kvm", os.F_OK)

    def check(self) -> list[dict]:
        items = []

        def add(title, ok, detail, status="fail"):
            items.append({"title": title, "status": "pass" if ok else status, "detail": detail})

        add("libvirt bindings", libvirt is not None, "python3-libvirt")
        for tool in ("qemu-img", "openssl"):
            add(tool, bool(shutil.which(tool)), shutil.which(tool) or "not found")
        iso = shutil.which("xorrisofs") or shutil.which("genisoimage")
        add("ISO writer", bool(iso), iso or "install xorriso")
        add("KVM", self.kvm(), "/dev/kvm present" if self.kvm() else "/dev/kvm is missing",
            "warn" if self.allow_emulation else "fail")
        try:
            with self._conn() as conn:
                add("libvirt connection", True, f"{self.uri}, {conn.getType()} {conn.getVersion()}")
        except LabdError as exc:
            add("libvirt connection", False, exc.message)
        return items

    def info(self) -> dict:
        with self._conn() as conn:
            _, memory_mib, cpus, *_ = conn.getInfo()
        available = 0
        with contextlib.suppress(OSError), open("/proc/meminfo") as handle:
            for line in handle:
                if line.startswith("MemAvailable:"):
                    available = int(line.split()[1]) // 1024
        return {"cpus": cpus, "memory_mib": memory_mib, "memory_available_mib": available}

    def ensure_network(self, name: str, xml: str):
        with self._conn() as conn:
            net = self._find(conn.networkLookupByName, name) or conn.networkDefineXML(xml)
            if not net.isActive():
                net.create()
            net.setAutostart(True)

    def remove_network(self, name: str):
        with self._conn() as conn:
            net = self._find(conn.networkLookupByName, name)
            if net is None:
                return
            if net.isActive():
                net.destroy()
            net.undefine()

    def define_domain(self, xml: str):
        with self._conn() as conn:
            conn.defineXML(xml)

    def state(self, name: str) -> str:
        with self._conn() as conn:
            domain = self._find(conn.lookupByName, name)
            return "missing" if domain is None else STATES.get(domain.state()[0], "stopped")

    def action(self, name: str, verb: str):
        """verb: create (start), shutdown, destroy, reboot, suspend, resume."""
        if verb not in {"create", "shutdown", "destroy", "reboot", "suspend", "resume"}:
            raise LabdError("invalid", "Unknown action")
        with self._conn() as conn:
            getattr(self._domain(conn, name), verb)()

    def attach(self, name: str, device_xml: str):
        with self._conn() as conn:
            domain = self._domain(conn, name)
            flags = libvirt.VIR_DOMAIN_AFFECT_CONFIG
            if domain.isActive():
                flags |= libvirt.VIR_DOMAIN_AFFECT_LIVE
            domain.attachDeviceFlags(device_xml, flags)

    def remove_domain(self, name: str):
        with self._conn() as conn:
            domain = self._find(conn.lookupByName, name)
            if domain is None:
                return
            if domain.isActive():
                domain.destroy()
            domain.undefine()

    def tagged(self) -> tuple[list[tuple[str, dict]], list[tuple[str, dict]]]:
        """(domains, networks) that carry labd's metadata. Everything else is invisible to the service."""
        with self._conn() as conn:
            found = []
            for objects in (conn.listAllDomains(), conn.listAllNetworks()):
                group = []
                for item in objects:
                    if item.name().startswith(xmlgen.PREFIX):
                        tag = xmlgen.parse_tag(item.XMLDesc())
                        if tag:
                            group.append((item.name(), tag))
                found.append(group)
        return found[0], found[1]

    def open_console(self, name: str, device: str | None) -> "LibvirtStream":
        """A live stream to one console. device None is the serial console."""
        if libvirt is None:
            raise LabdError("unavailable", "python3-libvirt is not installed")
        conn = stream = None
        try:
            conn = libvirt.open(self.uri)
            domain = conn.lookupByName(name)
            stream = conn.newStream(libvirt.VIR_STREAM_NONBLOCK)
            domain.openConsole(device, stream, libvirt.VIR_DOMAIN_CONSOLE_FORCE)
        except libvirt.libvirtError as exc:
            if conn is not None:
                conn.close()
            raise LabdError("conflict", f"Console not available: {exc.get_error_message()}"[:300]) from None
        return LibvirtStream(conn, stream)

    def channel_request(self, name: str, channel: str, line: str, expect_reply: bool,
                        seconds: float = 3.0, prefix: str = "", limit: int = 1024) -> str:
        """Send one line to the guest agent. Returns its one-line reply, or "" if none came.

        With `prefix`, lines that do not start with it (a late answer to an earlier request)
        are skipped. One request at a time per machine: the channel cannot be opened twice."""
        with self._channel_locks.setdefault(name, threading.Lock()), self._conn() as conn:
            domain = self._domain(conn, name)
            stream = conn.newStream(libvirt.VIR_STREAM_NONBLOCK)
            domain.openChannel(channel, stream, libvirt.VIR_DOMAIN_CHANNEL_FORCE)
            reply, found = b"", ""
            deadline = time.monotonic() + seconds
            try:
                pending = line.encode() + b"\n"
                while pending and time.monotonic() < deadline:  # a long line goes in pieces
                    sent = stream.send(pending[:4096])
                    if sent == -2 or sent == 0:
                        time.sleep(0.02)
                        continue
                    pending = pending[sent:]
                while expect_reply and not found and time.monotonic() < deadline:
                    chunk = stream.recv(65536)
                    if chunk == -2 or not chunk:
                        time.sleep(0.05)
                        continue
                    reply += chunk
                    while b"\n" in reply and not found:
                        first, reply = reply.split(b"\n", 1)
                        text = first.decode(errors="replace")
                        if text.startswith(prefix):
                            found = text
                    if len(reply) > limit:  # an endless line from the guest
                        break
                if not expect_reply:
                    time.sleep(0.1)  # let the line leave before the stream is torn down
            finally:
                with contextlib.suppress(libvirt.libvirtError):
                    stream.abort()
        return found[:limit]

    def console_probe(self, name: str, seconds: float = 4.0) -> bool:
        """Is there a login prompt on the serial console? Never takes over a console in use."""
        with self._conn() as conn:
            domain = self._domain(conn, name)
            stream = conn.newStream(libvirt.VIR_STREAM_NONBLOCK)
            try:
                domain.openConsole(None, stream, libvirt.VIR_DOMAIN_CONSOLE_SAFE)
            except libvirt.libvirtError:
                return False
            seen = b""
            deadline = time.monotonic() + seconds
            try:
                stream.send(b"\r")
                while time.monotonic() < deadline and b"login:" not in seen:
                    chunk = stream.recv(4096)
                    if chunk == -2 or not chunk:
                        time.sleep(0.1)
                        continue
                    seen = (seen + chunk)[-4096:]
            finally:
                with contextlib.suppress(libvirt.libvirtError):
                    stream.abort()
        return b"login:" in seen


class LibvirtStream:
    """read() gives bytes, b"" when there is nothing yet, or None once the console has gone."""

    def __init__(self, conn, stream):
        self.conn, self.stream = conn, stream
        self._lock = threading.Lock()

    def read(self):
        with self._lock:
            try:
                chunk = self.stream.recv(4096)
            except libvirt.libvirtError:
                return None
        if chunk == -2:
            return b""
        return chunk or None

    def write(self, data: bytes):
        deadline = time.monotonic() + 5
        while data and time.monotonic() < deadline:
            with self._lock:
                try:
                    sent = self.stream.send(data)
                except libvirt.libvirtError:
                    return
            if sent == -2 or sent == 0:
                time.sleep(0.01)
                continue
            data = data[sent:]

    def close(self):
        with self._lock, contextlib.suppress(libvirt.libvirtError):
            self.stream.abort()
        with contextlib.suppress(libvirt.libvirtError):
            self.conn.close()
