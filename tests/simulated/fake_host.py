"""A stand-in hypervisor for labd. It proves nothing about real virtualization."""
from labd import xmlgen
from labd.errors import LabdError


class FakeHost:
    def __init__(self):
        self.networks = {}
        self.domains = {}  # name -> {"xml": str, "state": str}
        self.fail_on = set()
        self.boots = True
        self.available_mib = 16000
        self.consoles = []  # fake streams: they echo, they are not shells
        self.setup = "status ok"
        self.channel_lines = []

    def _maybe_fail(self, what):
        if what in self.fail_on:
            raise LabdError("failed", f"injected failure in {what}")

    def kvm(self):
        return True

    def check(self):
        return [{"title": "Fake hypervisor", "status": "pass", "detail": "tests only"}]

    def info(self):
        return {"cpus": 8, "memory_mib": 32000, "memory_available_mib": self.available_mib}

    def ensure_network(self, name, xml):
        self._maybe_fail("network")
        self.networks[name] = xml

    def remove_network(self, name):
        self.networks.pop(name, None)

    def define_domain(self, xml):
        self._maybe_fail("define")
        name = xml.split("<name>")[1].split("</name>")[0]
        self.domains[name] = {"xml": xml, "state": "stopped"}

    def state(self, name):
        return self.domains.get(name, {}).get("state", "missing")

    def action(self, name, verb):
        self._maybe_fail(verb)
        self.domains[name]["state"] = {"create": "running", "shutdown": "stopped", "destroy": "stopped",
                                       "reboot": "running", "suspend": "paused", "resume": "running"}[verb]

    def attach(self, name, device_xml):
        self._maybe_fail("attach")

    def remove_domain(self, name):
        self._maybe_fail("remove")
        self.domains.pop(name, None)

    def tagged(self):
        return tuple([(name, tag) for name, xml in group.items() if (tag := xmlgen.parse_tag(xml))]
                     for group in ({n: d["xml"] for n, d in self.domains.items()}, self.networks))

    def console_probe(self, name, seconds=4.0):
        return self.boots

    def open_console(self, name, device):
        stream = FakeStream()
        self.consoles.append((name, device, stream))
        return stream

    def channel_request(self, name, channel, line, expect_reply, seconds=3.0):
        self.channel_lines.append((name, line))
        return "ok" if line.startswith("resize ") else self.setup


class FakeStream:
    """Echoes what is written. It exists to test plumbing, never to stand in for Linux."""

    def __init__(self):
        self.pending = [b"fake console\r\n"]
        self.written = b""
        self.closed = False

    def read(self):
        if self.closed:
            return None
        return self.pending.pop(0) if self.pending else b""

    def write(self, data):
        self.written += data
        self.pending.append(data)

    def close(self):
        self.closed = True
