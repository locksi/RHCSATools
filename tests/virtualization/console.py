"""Drive a guest's serial console through `virsh console`, as a person at the host would.

This is test tooling. The application and labd offer no way to run commands in a guest.
"""
import os
import re
import select
import subprocess
import time

ANSI = re.compile(rb"\x1b(\[[0-9;?]*[a-zA-Z]|\][^\x07]*\x07|[=>()][A-Z0-9]?)")


class Console:
    def __init__(self, uri, domain):
        self.master, slave = os.openpty()
        self.process = subprocess.Popen(["virsh", "-c", uri, "console", "--force", domain],
                                        stdin=slave, stdout=slave, stderr=slave, close_fds=True,
                                        start_new_session=True)
        os.close(slave)
        self.buffer = b""

    @classmethod
    def over(cls, connection):
        """The same driver over a socket: here, the lab service's own console relay."""
        console = cls.__new__(cls)
        console.master, console.process, console.connection, console.buffer = (
            connection.fileno(), None, connection, b"")
        return console

    def close(self):
        if self.process is None:
            self.connection.close()
            return
        self.process.kill()
        self.process.wait()
        os.close(self.master)

    def send(self, text):
        os.write(self.master, text.encode())

    def expect(self, pattern, timeout):
        wanted = re.compile(pattern.encode())
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            found = wanted.search(self.buffer)
            if found:
                self.buffer = self.buffer[found.end():]
                return found
            if select.select([self.master], [], [], 1)[0]:
                try:
                    self.buffer = ANSI.sub(b"", self.buffer + os.read(self.master, 4096))
                except OSError:
                    raise AssertionError("The console closed") from None
        raise AssertionError(f"Timed out waiting for {pattern!r}. Last output: {self.buffer[-600:]!r}")

    def login(self, user, password, timeout):
        """First boot may still be setting passwords when the prompt first appears, so retry."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                self.send("\r")
                found = self.expect(r"(login: |\$ |# )", 15)
                if found.group(1) != b"login: ":
                    self.send("exit\r")
                    self.expect("login: ", 30)
                self.send(user + "\r")
                self.expect("assword:", 30)
                self.send(password + "\r")
                if self.expect(r"(# |Login incorrect)", 90).group(1) == b"# ":
                    self.run("stty -echo cols 250; unalias -a; export LANG=C PAGER=cat")
                    return
            except AssertionError:
                pass
            time.sleep(5)
        raise AssertionError(f"Could not log in as {user}: {self.buffer[-600:]!r}")

    def run(self, command, timeout=180):
        """Returns (exit status, output)."""
        self.buffer = b""
        # The quotes keep the marker out of the echoed command line.
        self.send(f'echo "BE""GIN"; {command}; echo "E""ND $?"\r')
        self.expect("BEGIN\r*\n", timeout)
        wanted = re.compile(rb"END (\d+)")
        deadline = time.monotonic() + timeout
        while not (found := wanted.search(self.buffer)):
            if time.monotonic() > deadline:
                raise AssertionError(f"Command did not finish: {command}")
            if select.select([self.master], [], [], 1)[0]:
                self.buffer = ANSI.sub(b"", self.buffer + os.read(self.master, 4096))
        output = self.buffer[:found.start()].decode(errors="replace").replace("\r", "")
        self.buffer = self.buffer[found.end():]
        return int(found.group(1)), output.strip()
