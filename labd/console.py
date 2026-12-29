"""One open stream per machine console, shared safely.

The hub keeps the stream and recent output so a browser can reconnect without losing
the screen. Only one client is attached at a time; attaching disconnects the previous one.
Nothing typed or printed is logged or written to disk.
"""
import contextlib
import re
import socket
import threading
import time

BACKLOG = 64 * 1024
EMERGENCY = re.compile(rb"You are in (?:emergency|rescue) mode|Give root password for maintenance"
                       rb"|Cannot open access to console, the root account is locked")
# Sequences that make a terminal answer (device and status reports, mode, colour and
# capability queries). The answer arrives as keyboard input, so replaying an old query
# would type junk into whatever is running now.
QUERIES = re.compile(
    rb"\x1b\[[<>=?]?[0-9;]*c|\x1b\[\??[0-9;]*n|\x1b\[\??[0-9;]*\$p|\x1b\[>[0-9]*q"
    rb"|\x1b\[(?:1[1-9]|2[01])(?:;[0-9]*)*t|\x1b\[\?u|\x1bZ"
    rb"|\x1b\][0-9]+;(?:[0-9]+;)?\?(?:;\?)*(?:\x07|\x1b\\)|\x1bP[$+]q[^\x1b]{0,200}\x1b\\")


class Session:
    def __init__(self, stream, on_close):
        self.stream = stream
        self.backlog = bytearray()
        self.client = None
        self.closed = False
        self.heard_at = time.monotonic()
        self._lock = threading.Lock()
        self._on_close = on_close
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        idle = 0.01
        while not self.closed:
            data = self.stream.read()
            if data is None:
                break
            if not data:
                idle = min(idle * 1.5, 0.05)
                time.sleep(idle)
                continue
            idle = 0.01
            with self._lock:
                self.heard_at = time.monotonic()
                self.backlog += data
                del self.backlog[:-BACKLOG]
                self._send(data)
        self.close()

    def _send(self, data):
        if self.client is None:
            return
        try:
            self.client.sendall(data)
        except OSError:
            self._drop()

    def _drop(self):
        if self.client is not None:
            with contextlib.suppress(OSError):
                self.client.shutdown(socket.SHUT_RDWR)
            self.client = None

    def attach(self, client):
        with self._lock:
            self._drop()
            self.client = client
            if self.backlog:
                self._send(QUERIES.sub(b"", bytes(self.backlog)))

    def detach(self, client):
        with self._lock:
            if self.client is client:
                self.client = None

    def write(self, client, data: bytes):
        if self.client is client and not self.closed:
            self.stream.write(data)

    def boot_state(self, quiet_seconds: float = 15.0) -> str:
        """"login", "emergency" or "booting", from what the console has said since it was cleared."""
        with self._lock:
            seen = bytes(self.backlog)
            quiet = time.monotonic() - self.heard_at > quiet_seconds
        if EMERGENCY.search(seen):
            return "emergency"
        if b"login:" in seen:
            return "login"
        if quiet and not self.closed:  # the prompt may have been printed before we attached
            self.heard_at = time.monotonic()
            self.stream.write(b"\r")
        return "booting"

    def clear(self):
        with self._lock:
            self.backlog.clear()

    def close(self):
        with self._lock:
            if self.closed:
                return
            self.closed = True
            self._drop()
        with contextlib.suppress(Exception):
            self.stream.close()
        self._on_close()


class Hub:
    def __init__(self):
        self._sessions: dict[tuple, Session] = {}
        self._lock = threading.RLock()

    def get(self, key):
        return self._sessions.get(key)

    def open(self, key, opener) -> Session:
        with self._lock:
            session = self._sessions.get(key)
            if session is None or session.closed:
                session = self._sessions[key] = Session(opener(), lambda: self._forget(key))
            return session

    def _forget(self, key):
        with self._lock:
            if key in self._sessions and self._sessions[key].closed:
                del self._sessions[key]

    def _matching(self, instance, lab):
        return [s for k, s in list(self._sessions.items()) if k[:2] == (instance, lab)]

    def close_lab(self, instance, lab):
        for session in self._matching(instance, lab):
            session.close()

    def clear_lab(self, instance, lab):
        for session in self._matching(instance, lab):
            session.clear()
